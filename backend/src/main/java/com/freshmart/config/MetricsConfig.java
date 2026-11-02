package com.freshmart.config;

import io.micrometer.common.KeyValue;
import io.micrometer.common.KeyValues;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.server.observation.DefaultServerRequestObservationConvention;
import org.springframework.http.server.observation.ServerRequestObservationContext;
import org.springframework.http.server.observation.ServerRequestObservationConvention;

@Configuration(proxyBeanMethods = false)
public class MetricsConfig {
    @Bean
    ServerRequestObservationConvention privateRequestMetrics() {
        return new DefaultServerRequestObservationConvention() {
            @Override
            protected KeyValue uri(ServerRequestObservationContext context) {
                // Security-filter failures (including database-related 503s) have no
                // MVC route yet. Count them as API traffic without recording raw paths.
                if (context.getPathPattern() == null && context.getCarrier() != null
                        && context.getCarrier().getRequestURI().startsWith("/api/")) {
                    return KeyValue.of("uri", "/api/unmatched");
                }
                return super.uri(context);
            }

            @Override
            public KeyValues getHighCardinalityKeyValues(ServerRequestObservationContext context) {
                // Do not attach full URLs/query strings, even if tracing is enabled later.
                return KeyValues.empty();
            }
        };
    }
}
