package io.kestra.plugin.mongodb;

import java.util.Map;

import org.junit.jupiter.api.TestInstance;

import com.mongodb.client.MongoClient;
import com.mongodb.client.MongoClients;

import io.kestra.core.junit.annotations.KestraTest;
import io.kestra.core.runners.RunContextFactory;

import io.micronaut.test.support.TestPropertyProvider;
import jakarta.inject.Inject;

/**
 * Regression Replay service overlay for the upstream Testcontainers fixture of the same name.
 *
 * <p>
 * Upstream starts mongo:9.0 through the Docker API. Regression Replay does not give repository
 * code a Docker API, so the runner starts the same mongo:9.0 image as a single-node replica set
 * on an internal network and passes its URI in RR_MONGODB_URI. The public members are unchanged,
 * and the test classes that extend this fixture are not modified.
 */
@KestraTest
@TestInstance(TestInstance.Lifecycle.PER_CLASS)
public class MongoDbContainer implements TestPropertyProvider {

    protected static String connectionUri;

    static {
        connectionUri = System.getenv("RR_MONGODB_URI");
        if (connectionUri == null || connectionUri.isBlank()) {
            throw new IllegalStateException("RR_MONGODB_URI is not set: the runner did not provide the MongoDB service");
        }
    }

    @Inject
    protected RunContextFactory runContextFactory;

    @Override
    public Map<String, String> getProperties() {
        return Map.of("kestra.variables.globals.mongodb-uri", connectionUri);
    }

    protected static MongoClient getMongoClient() {
        return MongoClients.create(connectionUri);
    }
}
