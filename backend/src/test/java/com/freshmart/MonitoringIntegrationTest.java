package com.freshmart;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalManagementPort;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.context.ContextConfiguration;
import static org.assertj.core.api.Assertions.assertThat;

@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT, properties = {
        "management.server.port=0", "management.prometheus.metrics.export.enabled=true",
        "spring.datasource.url=jdbc:h2:mem:freshmart-monitoring-test;MODE=PostgreSQL;DB_CLOSE_DELAY=-1",
        "app.monitoring.token=monitoring-test-only-token-with-32-characters"})
@ContextConfiguration(initializers = TestDatabaseSafety.class)
@ActiveProfiles("test")
class MonitoringIntegrationTest {
    private static final String TOKEN = "monitoring-test-only-token-with-32-characters";
    @LocalServerPort int appPort;
    @LocalManagementPort int managementPort;
    final HttpClient client = HttpClient.newHttpClient();

    HttpResponse<String> get(int port, String path, String token) throws Exception {
        var request = HttpRequest.newBuilder(URI.create("http://127.0.0.1:" + port + path));
        if (token != null) request.header("Authorization", "Bearer " + token);
        return client.send(request.GET().build(), HttpResponse.BodyHandlers.ofString());
    }

    @Test void privateListenerRequiresDedicatedCredentialAndExposesOnlyPrometheus() throws Exception {
        assertThat(get(managementPort, "/actuator/prometheus", null).statusCode()).isEqualTo(401);
        assertThat(get(managementPort, "/actuator/prometheus", "wrong-token").statusCode()).isEqualTo(401);
        assertThat(get(appPort, "/actuator/prometheus", TOKEN).statusCode()).isEqualTo(401);
        for (String path : new String[]{"/actuator/env", "/actuator/heapdump", "/actuator", "/api/auth/csrf"}) {
            assertThat(get(managementPort, path, TOKEN).statusCode()).isEqualTo(401);
        }
        assertThat(get(appPort, "/api/auth/me", TOKEN).statusCode()).isEqualTo(401);
        assertThat(get(appPort, "/api/auth/csrf", null).statusCode()).isEqualTo(200);
        var scrape = get(managementPort, "/actuator/prometheus", TOKEN);
        assertThat(scrape.statusCode()).isEqualTo(200);
        assertThat(scrape.body()).contains("jvm_memory_used_bytes", "process_cpu_usage", "http_server_requests_seconds_count");
    }

    @Test void metricsNeverIncludeHeadersQueryStringsOrUnmatchedRawPaths() throws Exception {
        get(appPort, "/api/auth/csrf?customer=private-customer@example.test&password=private-password", null);
        get(appPort, "/api/unknown-private-customer", "private-authentication-token");
        var scrape = get(managementPort, "/actuator/prometheus", TOKEN).body();
        assertThat(scrape).contains("uri=\"/api/auth/csrf\"")
                .doesNotContain("private-customer", "private-password", "private-authentication-token", TOKEN);
        assertThat(scrape).contains("http_server_requests_seconds_bucket");
        assertThat(scrape).contains("uri=\"/api/unmatched\"");
    }
}
