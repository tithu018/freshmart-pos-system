package com.freshmart.config;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.annotation.Order;
import org.springframework.core.env.Environment;
import org.springframework.security.authorization.AuthorizationDecision;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.http.SessionCreationPolicy;
import org.springframework.security.web.SecurityFilterChain;

/** The scrape credential cannot authenticate to the POS, and POS cookies cannot scrape. */
@Configuration(proxyBeanMethods = false)
public class MonitoringSecurityConfig {
    @Bean
    @Order(1)
    SecurityFilterChain monitoringSecurity(HttpSecurity http, Environment environment) throws Exception {
        String token = environment.getProperty("app.monitoring.token", "");
        byte[] expected = ("Bearer " + token).getBytes(StandardCharsets.UTF_8);
        http.securityMatcher(request -> request.getRequestURI().startsWith("/actuator")
                        || request.getLocalPort() == managementPort(environment))
                .csrf(config -> config.disable())
                .cors(config -> config.disable())
                .sessionManagement(config -> config.sessionCreationPolicy(SessionCreationPolicy.STATELESS))
                .requestCache(config -> config.disable())
                .formLogin(config -> config.disable())
                .httpBasic(config -> config.disable())
                .logout(config -> config.disable())
                .authorizeHttpRequests(config -> config.anyRequest().access((authentication, context) -> {
                    var request = context.getRequest();
                    String supplied = request.getHeader("Authorization");
                    boolean allowed = token.length() >= 32 && supplied != null
                            && request.getLocalPort() == managementPort(environment)
                            && "GET".equals(request.getMethod())
                            && "/actuator/prometheus".equals(request.getRequestURI())
                            && MessageDigest.isEqual(expected, supplied.getBytes(StandardCharsets.UTF_8));
                    return new AuthorizationDecision(allowed);
                }))
                .exceptionHandling(config -> config
                        .authenticationEntryPoint((request, response, exception) -> response.setStatus(401))
                        .accessDeniedHandler((request, response, exception) -> response.setStatus(403)));
        return http.build();
    }

    private static int managementPort(Environment environment) {
        return environment.getProperty("local.management.port", Integer.class,
                environment.getProperty("management.server.port", Integer.class, 9091));
    }
}
