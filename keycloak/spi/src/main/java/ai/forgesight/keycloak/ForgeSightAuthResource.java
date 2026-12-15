package ai.forgesight.keycloak;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.ws.rs.Consumes;
import jakarta.ws.rs.HeaderParam;
import jakarta.ws.rs.POST;
import jakarta.ws.rs.Path;
import jakarta.ws.rs.Produces;
import jakarta.ws.rs.core.MediaType;
import jakarta.ws.rs.core.Response;
import java.util.logging.Logger;
import org.keycloak.common.ClientConnection;
import org.keycloak.models.ClientModel;
import org.keycloak.models.KeycloakSession;
import org.keycloak.models.RealmModel;
import org.keycloak.models.RoleModel;
import org.keycloak.models.UserCredentialModel;
import org.keycloak.models.UserModel;
import org.keycloak.services.managers.BruteForceProtector;
import org.keycloak.services.resource.RealmResourceProvider;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.Locale;
import java.util.Map;
import java.util.Set;

/**
 * Confidential backend-only resource for verifying email/password credentials
 * directly against Keycloak's credential store and BruteForceProtector without
 * using OAuth2 ROPC password-grant tokens.
 */
public class ForgeSightAuthResource implements RealmResourceProvider {

    private static final Logger LOG = Logger.getLogger(ForgeSightAuthResource.class.getName());
    private static final ObjectMapper MAPPER = new ObjectMapper();
    private static final String EXPECTED_BACKEND_CLIENT = "forgesight-backend";
    private static final Set<String> LOOPBACK_ADDRS = Set.of("127.0.0.1", "::1", "0:0:0:0:0:0:0:1");

    private final KeycloakSession session;

    public ForgeSightAuthResource(KeycloakSession session) {
        this.session = session;
    }

    @Override
    public Object getResource() {
        return this;
    }

    @Override
    public void close() {
        // Request-scoped provider; closed by Keycloak.
    }

    @POST
    @Path("verify-credentials")
    @Consumes(MediaType.APPLICATION_JSON)
    @Produces(MediaType.APPLICATION_JSON)
    public Response verifyCredentials(
            @HeaderParam("X-ForgeSight-Client-Id") String clientIdHeader,
            @HeaderParam("X-ForgeSight-Client-Secret") String clientSecretHeader,
            String rawBody
    ) {
        ClientConnection conn = session.getContext().getConnection();
        String remoteAddr = conn != null && conn.getRemoteAddr() != null ? conn.getRemoteAddr() : "";
        if (!LOOPBACK_ADDRS.contains(remoteAddr)) {
            LOG.warning(String.format("Rejected non-loopback verify-credentials attempt from %s", remoteAddr));
            return errorResponse(Response.Status.FORBIDDEN, "loopback_only", "Endpoint restricted to trusted backend");
        }

        RealmModel realm = session.getContext().getRealm();
        if (realm == null) {
            return errorResponse(Response.Status.BAD_REQUEST, "invalid_realm", "Realm context missing");
        }

        String clientId = clientIdHeader == null ? "" : clientIdHeader.trim();
        if (!EXPECTED_BACKEND_CLIENT.equals(clientId) || clientSecretHeader == null || clientSecretHeader.isEmpty()) {
            return errorResponse(Response.Status.UNAUTHORIZED, "unauthorized_client", "Confidential client credentials required");
        }

        ClientModel client = realm.getClientByClientId(clientId);
        if (client == null || !client.isEnabled() || client.isPublicClient()) {
            return errorResponse(Response.Status.UNAUTHORIZED, "unauthorized_client", "Confidential backend client is unavailable");
        }
        String expectedSecret = client.getSecret();
        if (expectedSecret == null || expectedSecret.isEmpty() || !constantTimeEquals(expectedSecret, clientSecretHeader)) {
            LOG.warning("Rejected verify-credentials call with invalid backend client secret");
            return errorResponse(Response.Status.UNAUTHORIZED, "unauthorized_client", "Invalid confidential client secret");
        }

        Map<String, Object> payload;
        try {
            payload = MAPPER.readValue(rawBody == null ? "" : rawBody, new TypeReference<Map<String, Object>>() {});
        } catch (Exception ex) {
            return errorResponse(Response.Status.BAD_REQUEST, "invalid_payload", "Malformed JSON request");
        }

        String email = asTrimmedString(payload.get("email"));
        Object rawPassword = payload.get("password");
        String password = rawPassword instanceof String ? (String) rawPassword : "";
        if (email.isEmpty() || password.isEmpty()) {
            return errorResponse(Response.Status.BAD_REQUEST, "missing_credentials", "Email and password are required");
        }

        String normalizedEmail = email.toLowerCase(Locale.ROOT);
        UserModel user = session.users().getUserByEmail(realm, normalizedEmail);
        if (user == null) {
            return errorResponse(Response.Status.UNAUTHORIZED, "invalid_credentials", "Invalid email or password");
        }
        if (!user.isEnabled()) {
            return errorResponse(Response.Status.FORBIDDEN, "account_disabled", "User account is disabled");
        }

        BruteForceProtector bruteForce = realm.isBruteForceProtected()
                ? session.getProvider(BruteForceProtector.class)
                : null;
        if (bruteForce != null && (bruteForce.isTemporarilyDisabled(session, realm, user)
                || bruteForce.isPermanentlyLockedOut(session, realm, user))) {
            return errorResponse(
                    423,
                    "account_locked",
                    "Account is temporarily locked due to failed login attempts"
            );
        }

        boolean valid = user.credentialManager().isValid(UserCredentialModel.password(password));
        if (!valid) {
            if (bruteForce != null) {
                bruteForce.failedLogin(realm, user, conn, session.getContext().getUri(), Set.of("password"));
            }
            return errorResponse(Response.Status.UNAUTHORIZED, "invalid_credentials", "Invalid email or password");
        }

        if (!user.isEmailVerified()) {
            return errorResponse(Response.Status.FORBIDDEN, "email_not_verified", "Verified email address is required");
        }

        boolean updatePasswordRequired = user.getRequiredActionsStream()
                .anyMatch(action -> UserModel.RequiredAction.UPDATE_PASSWORD.name().equals(action));
        if (updatePasswordRequired) {
            return errorResponse(
                    Response.Status.FORBIDDEN,
                    "password_update_required",
                    "Account password update is required before signing in"
            );
        }

        if (bruteForce != null) {
            bruteForce.successfulLogin(realm, user, conn, session.getContext().getUri(), Set.of("password"));
        }

        Set<String> roleNames = new LinkedHashSet<>();
        user.getRoleMappingsStream().map(RoleModel::getName).forEach(roleNames::add);
        ClientModel frontendClient = realm.getClientByClientId("forgesight-frontend");
        if (frontendClient != null) {
            user.getClientRoleMappingsStream(frontendClient).map(RoleModel::getName).forEach(roleNames::add);
        }

        String displayName = buildDisplayName(user);
        String tenantId = user.getFirstAttribute("tenant_id");

        Map<String, Object> result = new LinkedHashMap<>();
        result.put("sub", user.getId());
        result.put("username", user.getUsername());
        result.put("email", user.getEmail() != null ? user.getEmail().trim().toLowerCase(Locale.ROOT) : normalizedEmail);
        result.put("email_verified", user.isEmailVerified());
        result.put("display_name", displayName);
        result.put("tenant_id", tenantId != null && !tenantId.isBlank() ? tenantId.trim() : null);
        result.put("roles", new ArrayList<>(roleNames));

        return Response.ok(result, MediaType.APPLICATION_JSON).build();
    }

    private static String buildDisplayName(UserModel user) {
        String first = user.getFirstName() == null ? "" : user.getFirstName().trim();
        String last = user.getLastName() == null ? "" : user.getLastName().trim();
        String full = (first + " " + last).trim();
        if (!full.isEmpty()) {
            return full;
        }
        return user.getUsername() != null ? user.getUsername() : "";
    }

    private static String asTrimmedString(Object value) {
        return value instanceof String ? ((String) value).trim() : "";
    }

    private static boolean constantTimeEquals(String a, String b) {
        return MessageDigest.isEqual(a.getBytes(StandardCharsets.UTF_8), b.getBytes(StandardCharsets.UTF_8));
    }

    private static Response errorResponse(Response.Status status, String code, String detail) {
        return errorResponse(status.getStatusCode(), code, detail);
    }

    private static Response errorResponse(int statusCode, String code, String detail) {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("error", code);
        body.put("detail", detail);
        return Response.status(statusCode).entity(body).type(MediaType.APPLICATION_JSON).build();
    }
}
