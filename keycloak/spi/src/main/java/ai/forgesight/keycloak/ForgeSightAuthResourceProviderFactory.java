package ai.forgesight.keycloak;

import org.keycloak.Config;
import org.keycloak.models.KeycloakSession;
import org.keycloak.models.KeycloakSessionFactory;
import org.keycloak.services.resource.RealmResourceProvider;
import org.keycloak.services.resource.RealmResourceProviderFactory;

/**
 * Registers the confidential ForgeSight credential-verification endpoint at
 * /realms/<realm>/forgesight-auth for backend-only invocation.
 */
public class ForgeSightAuthResourceProviderFactory implements RealmResourceProviderFactory {

    public static final String PROVIDER_ID = "forgesight-auth";

    @Override
    public String getId() {
        return PROVIDER_ID;
    }

    @Override
    public RealmResourceProvider create(KeycloakSession session) {
        return new ForgeSightAuthResource(session);
    }

    @Override
    public void init(Config.Scope config) {
        // No static startup configuration required.
    }

    @Override
    public void postInit(KeycloakSessionFactory factory) {
        // No post-initialization listeners required.
    }

    @Override
    public void close() {
        // Stateless factory.
    }
}
