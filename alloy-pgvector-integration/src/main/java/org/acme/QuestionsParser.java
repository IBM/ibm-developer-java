package org.acme;

import jakarta.enterprise.context.ApplicationScoped;
import jakarta.inject.Inject;
import org.eclipse.microprofile.config.inject.ConfigProperty;
import org.jboss.logging.Logger;
import tools.jackson.core.JsonParser;
import tools.jackson.core.JsonToken;
import tools.jackson.databind.ObjectMapper;

import java.io.IOException;
import java.io.InputStream;

import java.net.URI;

import java.util.ArrayList;
import java.util.List;

@ApplicationScoped
public class QuestionsParser {

    @Inject
    Logger logger;

    @Inject
    ObjectMapper objectMapper;

    @ConfigProperty(name = "questions.number", defaultValue = "100")
    int numberOfQuestions;

    @ConfigProperty(name = "questions.url")
    URI questionsUri;

    List<QuestionPojo> parseQuestions() throws IOException {
        List<QuestionPojo> questions = new ArrayList<>();

        logger.infof("Starting importing questions from %s", questionsUri);

        try (InputStream input = questionsUri.toURL().openStream();
             JsonParser parser = objectMapper.createParser(input)) {

            // Expect START_ARRAY
            if (parser.nextToken() != JsonToken.START_ARRAY) {
                throw new IllegalStateException("Expected an array");
            }

            int currentQuestion = 0;
            // Iterate over objects inside array
            while (parser.nextToken() == JsonToken.START_OBJECT
                    && currentQuestion < numberOfQuestions) {

                String round = null;
                String question = null;

                while (parser.nextToken() != JsonToken.END_OBJECT) {
                    String fieldName = parser.currentName();
                    parser.nextToken(); // move to value token
                    switch (fieldName) {
                        case "Round" -> round = parser.getValueAsString();
                        case "Question" -> question = parser.getValueAsString();
                        default -> parser.skipChildren();
                    }
                }
                currentQuestion++;
                questions.add(new QuestionPojo(question, round));
            }
        }

        logger.infof("Imported %d questions", questions.size());
        return questions;
    }

}
