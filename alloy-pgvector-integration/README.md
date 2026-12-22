# alloy-pgvector-integration

## Dependency licensing

This repository contains Apache-2.0-licensed example source code. This example depends on IronCore Alloy (`ironcore-alloy-java`), which is separately licensed under **AGPL-3.0-or-later**. The repository's Apache license does not apply to Alloy.

Distributing or hosting an application incorporating Alloy may require compliance with AGPL obligations for the combined application. IronCore also offers commercial licensing. See [IronCore's licensing options](https://github.com/IronCoreLabs/ironcore-alloy#license) before reusing this integration in another application.

This project uses Quarkus, the Supersonic Subatomic Java Framework.

If you want to learn more about Quarkus, please visit its website: <https://quarkus.io/>.

## Running the application in dev mode

Use JDK 25 to build and run this sample. Alloy uses the Java Foreign Function and Memory API to call its native library.

Start Docker or Podman before running the tests or starting dev mode. Quarkus Dev Services starts PostgreSQL 16 with pgvector and runs `initdb.sql`.

You can run your application in dev mode that enables live coding using:

```shell script
./mvnw quarkus:dev
```

> **_NOTE:_**  Quarkus now ships with a Dev UI, which is available in dev mode only at <http://localhost:8080/q/dev/>.

## Packaging and running the application

The application can be packaged using:

```shell script
./mvnw package
```

It produces the `quarkus-run.jar` file in the `target/quarkus-app/` directory.
Be aware that it’s not an _über-jar_ as the dependencies are copied into the `target/quarkus-app/lib/` directory.

The application is now runnable using `java --enable-native-access=ALL-UNNAMED -jar target/quarkus-app/quarkus-run.jar`.

If you want to build an _über-jar_, execute the following command:

```shell script
./mvnw package -Dquarkus.package.jar.type=uber-jar
```

The application, packaged as an _über-jar_, is now runnable using `java --enable-native-access=ALL-UNNAMED -jar target/*-runner.jar`.

## Creating a native executable

The container build uses GraalVM CE for JDK 25. On Linux ARM64, use a builder with the [GraalVM callback fix](https://github.com/oracle/graal/commit/328f7f9de7dca34cb130c63006bdb07868d24de9). The [native image configuration](src/main/resources/META-INF/native-image/org.acme/alloy-pgvector-integration/) delays the Alloy library lookup and callback setup until startup, after the sample extracts the platform library. The reachability metadata registers the foreign calls and callbacks used by the IronCore Alloy 0.16.3 Java bindings.

When upgrading Alloy, use the [GraalVM tracing agent](https://www.graalvm.org/jdk25/reference-manual/native-image/metadata/AutomaticMetadataCollection/) on the JVM while importing questions and querying `/round`. Review the `foreign` entries and Alloy reflection entries against the checked-in metadata. Run the following check from the repository root with Docker and JDK 25.

```shell
bash .github/scripts/smoke-runtime.sh alloy-pgvector-integration native
```

You can create a native executable using:

```shell script
./mvnw package -Dnative
```

Or, if you don't have GraalVM installed, you can run the native executable build in a container using:

```shell script
./mvnw package -Dnative -Dquarkus.native.container-build=true
```

You can then execute your native executable with: `./target/alloy-pgvector-integration-1.0.0-SNAPSHOT-runner`

If you want to learn more about building native executables, please consult <https://quarkus.io/guides/maven-tooling>.

## Related Guides

- LangChain4j Core ([guide](https://docs.quarkiverse.io/quarkus-langchain4j/dev/index.html)): Provides the basic integration with LangChain4j
- SmallRye OpenAPI ([guide](https://quarkus.io/guides/openapi-swaggerui)): Document your REST APIs with OpenAPI - comes with Swagger UI
- REST Jackson ([guide](https://quarkus.io/guides/rest#json-serialisation)): Jackson serialization support for Quarkus REST. This extension is not compatible with the quarkus-resteasy extension, or any of the extensions that depend on it
- Hibernate ORM with Panache ([guide](https://quarkus.io/guides/hibernate-orm-panache)): Simplify your persistence code for Hibernate ORM via the active record or the repository pattern
- JDBC Driver - PostgreSQL ([guide](https://quarkus.io/guides/datasource)): Connect to the PostgreSQL database via JDBC

## Provided Code

### Hibernate ORM

Create your first JPA entity

[Related guide section...](https://quarkus.io/guides/hibernate-orm)

[Related Hibernate with Panache section...](https://quarkus.io/guides/hibernate-orm-panache)


### REST

Easily start your REST Web Services

[Related guide section...](https://quarkus.io/guides/getting-started-reactive#reactive-jax-rs-resources)
