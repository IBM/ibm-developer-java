#!/usr/bin/env bash
set -euo pipefail

case "${1:-}" in
    alloy-pgvector-integration|regulatory-change-assistant) project=$1 ;;
    *) echo "Unknown runtime project" >&2; exit 2 ;;
esac

repo=$(cd "$(dirname "$0")/../.." && pwd)
cd "$repo/$project"
kind=${2:-}
case "$kind" in
    jvm) args=(-Dquarkus.package.jar.type=fast-jar) ;;
    legacy-jar) args=(-Dquarkus.package.jar.type=legacy-jar) ;;
    native) args=(-Dnative -Dquarkus.native.container-build=true -Dquarkus.native.container-runtime=docker) ;;
    *) echo "Expected jvm, legacy-jar or native" >&2; exit 2 ;;
esac
./mvnw -B -ntp package -DskipTests "${args[@]}"

scratch=$(mktemp -d)
prefix="runtime-smoke-${scratch##*.}"
prefix=$(echo "$prefix" | tr '[:upper:]' '[:lower:]')
db="$prefix-db"
app="$prefix-app"
ollama="$prefix-ollama"
image="$prefix:local"

cleanup() {
    local status=$?
    trap - EXIT
    set +e
    if (( status != 0 )); then
        for container in "$app" "$db" "$ollama"; do
            if docker container inspect "$container" >/dev/null 2>&1; then
                echo "Last log lines from $container" >&2
                docker logs --tail 150 "$container" >&2
            fi
        done
    fi
    docker rm -fv "$app" "$db" "$ollama" >/dev/null 2>&1
    docker network rm "$prefix" >/dev/null 2>&1
    docker image rm "$image" >/dev/null 2>&1
    rm -rf "$scratch"
    exit "$status"
}
trap cleanup EXIT

docker build --pull -f "src/main/docker/Dockerfile.$kind" -t "$image" .
docker network create "$prefix" >/dev/null
docker run -d --name "$db" --network "$prefix" --network-alias db \
    -e POSTGRES_DB=sample -e POSTGRES_USER=sample -e POSTGRES_PASSWORD=sample \
    pgvector/pgvector:0.8.1-pg16@sha256:33198da2828a14c30348d2ccb4750833d5ed9a44c88d840a0e523d7417120337 >/dev/null

# The initialization server only listens on its Unix socket. Wait for the final TCP server.
deadline=$((SECONDS + 90))
until docker exec "$db" pg_isready -q -h 127.0.0.1 -U sample -d sample; do
    if (( SECONDS >= deadline )); then echo 'PostgreSQL failed to start' >&2; exit 1; fi
    sleep 2
done
psql=(docker exec -i "$db" psql -v ON_ERROR_STOP=1 -U sample -d sample)
options=(
    --name "$app" --network "$prefix" -p 127.0.0.1::8080
    -e QUARKUS_DATASOURCE_JDBC_URL=jdbc:postgresql://db:5432/sample
    -e QUARKUS_DATASOURCE_USERNAME=sample -e QUARKUS_DATASOURCE_PASSWORD=sample
)

if [[ $project == alloy-pgvector-integration ]]; then
    "${psql[@]}" < src/main/resources/initdb.sql
    echo '[{"Round":"CI","Question":"Which planet is closest to the Sun?"}]' > "$scratch/questions.json"
    chmod 644 "$scratch/questions.json"
    options+=(
        --mount "type=bind,src=$scratch/questions.json,dst=/tmp/questions.json,readonly"
        -e QUESTIONS_URL=file:///tmp/questions.json
    )
    request='/round?query=planet&round=CI'
else
    "${psql[@]}" -c 'CREATE EXTENSION vector;'
    docker run -d --name "$ollama" --network "$prefix" --network-alias ollama \
        --mount "type=bind,src=$repo/.github/scripts/ollama-smoke-fixture.py,dst=/fixture.py,readonly" \
        python:3.13-alpine@sha256:9ef1a599f863231c3d91e941389bfdc4a2d6070557243d54df1a4e57015b960e \
        python /fixture.py >/dev/null
    # Docling validates its base URL at startup even when no documents are supplied.
    # Unexpected calls to the fixture return 404.
    options+=(
        -e QUARKUS_LANGCHAIN4J_OLLAMA_BASE_URL=http://ollama:11434
        -e QUARKUS_DOCLING_BASE_URL=http://ollama:11434
    )
    request='/copilot'
fi

docker run -d "${options[@]}" "$image" >/dev/null
address="http://$(docker port "$app" 8080/tcp)"
deadline=$((SECONDS + 150))
until curl --fail --silent --max-time 10 "$address$request" -o "$scratch/response.json"; do
    if [[ $(docker inspect --format '{{.State.Running}}' "$app") != true ]] || (( SECONDS >= deadline )); then
        echo "$project failed to serve $request" >&2
        exit 1
    fi
    sleep 2
done

if [[ $project == alloy-pgvector-integration ]]; then
    jq -e '. == [{"round":"CI","question":"Which planet is closest to the Sun?"}]' "$scratch/response.json"
    # Verify the stored round differs from the plaintext returned by the endpoint.
    "${psql[@]}" -Atc "SELECT count(*) FROM question WHERE round <> 'CI' AND vector_dims(embedding) = 384" | grep -qx 1
else
    jq -e '.answer == "Please provide a question about regulatory changes."' "$scratch/response.json"
    curl --fail --show-error --silent --max-time 35 "$address/copilot?q=What%20changed%3F" \
        | jq -e '.answer == "Fixture response for the regulatory question."'
fi
