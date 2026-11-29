package com.example.Tech.security;

import com.example.Tech.service.audit.AuditLogService;
import tools.jackson.databind.json.JsonMapper;
import lombok.RequiredArgsConstructor;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.HttpMethod;
import org.springframework.security.config.Customizer;
import org.springframework.security.config.annotation.method.configuration.EnableMethodSecurity;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.annotation.web.configurers.AbstractHttpConfigurer;
import org.springframework.security.config.http.SessionCreationPolicy;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.security.oauth2.server.resource.authentication.JwtAuthenticationConverter;
import org.springframework.security.oauth2.server.resource.web.authentication.BearerTokenAuthenticationFilter;
import org.springframework.security.web.SecurityFilterChain;

/**
 * Stateless JWT security (OAuth2 resource server, see JwtConfig).
 * <ul>
 *     <li>Auth endpoints, Swagger and uploaded images (GET /uploads/**) are public.</li>
 *     <li>Product catalogue (8 resources): GET is public, POST/PUT/PATCH/DELETE require ADMIN.</li>
 *     <li>GET /api/v1/stores (open stores for the checkout pickup picker) is public.</li>
 *     <li>POST /api/v1/recommendations and POST /api/v1/chat are public; the token is optional.</li>
 *     <li>/api/v1/admin/orders/**, /api/v1/admin/installments/** and
 *         /api/v1/admin/stores/{id}/inventory/** (store-scoped in the service), service requests,
 *         reports and the dashboard (scoped in the service) require STAFF, BRANCH_MANAGER or ADMIN;
 *         the rest of /api/v1/admin/** requires
 *         ADMIN; /api/v1/branch/** (own-branch management) requires BRANCH_MANAGER;
 *         any other /api/v1/** requires a valid access token.</li>
 *     <li>Everything else is denied.</li>
 * </ul>
 * A request that sends an invalid bearer token is rejected with 401 even on public endpoints.
 */
@Configuration
@EnableMethodSecurity
@RequiredArgsConstructor
public class SecurityConfig {

    static final String ADMIN = "ADMIN";

    static final String STAFF = "STAFF";

    static final String BRANCH_MANAGER = "BRANCH_MANAGER";

    /** Product catalogue resources: public reads, ADMIN-only writes (decision D4). */
    static final String[] CATALOG_PATHS = {
            "/api/v1/categories/**",
            "/api/v1/brands/**",
            "/api/v1/products/**",
            "/api/v1/product-variants/**",
            "/api/v1/attributes/**",
            "/api/v1/attribute-values/**",
            "/api/v1/product-images/**",
            "/api/v1/product-specifications/**"
    };

    private final RestAuthenticationEntryPoint authenticationEntryPoint;
    private final RestAccessDeniedHandler accessDeniedHandler;
    private final JwtAuthenticationConverter jwtAuthenticationConverter;
    private final SecurityErrorResponseWriter errorWriter;
    private final AuditLogService auditLogService;
    private final JsonMapper jsonMapper;

    @Bean
    public SecurityFilterChain securityFilterChain(HttpSecurity http) throws Exception {
        http
                .csrf(AbstractHttpConfigurer::disable)
                .cors(Customizer.withDefaults())
                .httpBasic(AbstractHttpConfigurer::disable)
                .formLogin(AbstractHttpConfigurer::disable)
                .sessionManagement(session -> session.sessionCreationPolicy(SessionCreationPolicy.STATELESS))
                .oauth2ResourceServer(oauth2 -> oauth2
                        .jwt(jwt -> jwt.jwtAuthenticationConverter(jwtAuthenticationConverter))
                        .authenticationEntryPoint(authenticationEntryPoint)
                        .accessDeniedHandler(accessDeniedHandler))
                .exceptionHandling(exceptions -> exceptions
                        .authenticationEntryPoint(authenticationEntryPoint)
                        .accessDeniedHandler(accessDeniedHandler))
                .authorizeHttpRequests(auth -> auth
                        .requestMatchers("/swagger-ui.html", "/swagger-ui/**", "/v3/api-docs/**").permitAll()
                        .requestMatchers("/error").permitAll()
                        .requestMatchers(HttpMethod.GET, "/uploads/**").permitAll()
                        .requestMatchers(HttpMethod.POST, "/api/v1/auth/**").permitAll()
                        .requestMatchers(HttpMethod.GET, "/api/v1/auth/google/config").permitAll()
                        .requestMatchers(HttpMethod.GET, "/api/v1/shipping-fee").permitAll()
                        .requestMatchers(HttpMethod.GET, "/api/v1/pages", "/api/v1/pages/*", "/api/v1/seo/*").permitAll()
                        .requestMatchers(HttpMethod.GET, CATALOG_PATHS).permitAll()
                        .requestMatchers(HttpMethod.GET, "/api/v1/stores").permitAll()
                        // home page blocks: flash sale + featured combos
                        .requestMatchers(HttpMethod.GET, "/api/v1/promotions/flash-sale", "/api/v1/combos/featured",
                                "/api/v1/reviews/highlights").permitAll()
                        .requestMatchers(HttpMethod.POST, "/api/v1/contact-requests").permitAll()
                        // Order progress page opened from the email link (the random token is the key)
                        .requestMatchers(HttpMethod.GET, "/api/v1/orders/track/*").permitAll()
                        // bank webhook: no token, the shared key is checked by the controller
                        .requestMatchers(HttpMethod.POST, "/api/v1/payments/webhook").permitAll()
                        .requestMatchers(HttpMethod.POST, "/api/v1/payments/installment/webhook").permitAll()
                        // Stripe webhook: no token, the Stripe-Signature header is checked by CardPaymentService
                        .requestMatchers(HttpMethod.POST, "/api/v1/payments/stripe/webhook").permitAll()                        // recommendations and the chatbot work for guests; a token makes them personal
                        .requestMatchers(HttpMethod.POST, "/api/v1/recommendations",
                                "/api/v1/recommendations/requirements-preview", "/api/v1/chat", "/api/v1/chat/stream")
                        .permitAll()
                        .requestMatchers(HttpMethod.GET, "/api/v1/chat/*/messages").permitAll()
                        // choices of the shopping-preference questionnaire (guests answer it too)
                        .requestMatchers(HttpMethod.GET, "/api/v1/recommendations/preference-options").permitAll()
                        .requestMatchers(HttpMethod.POST, CATALOG_PATHS).hasRole(ADMIN)
                        .requestMatchers(HttpMethod.PUT, CATALOG_PATHS).hasRole(ADMIN)
                        .requestMatchers(HttpMethod.PATCH, CATALOG_PATHS).hasRole(ADMIN)
                        .requestMatchers(HttpMethod.DELETE, CATALOG_PATHS).hasRole(ADMIN)
                        // suppliers: staff read them to fill a receipt, only an ADMIN changes them (checked again in the service)
                        .requestMatchers(HttpMethod.GET, "/api/v1/admin/suppliers", "/api/v1/admin/suppliers/**")
                        .hasAnyRole(STAFF, BRANCH_MANAGER, ADMIN)
                        // shop staff manage orders and installments too (must come before the ADMIN-only admin rule)
                        .requestMatchers("/api/v1/admin/orders/**", "/api/v1/admin/installments/**",
                                "/api/v1/admin/stores/*/inventory", "/api/v1/admin/stores/*/inventory/**",
                                "/api/v1/admin/stores/*/purchase-receipts", "/api/v1/admin/stores/*/purchase-receipts/**",
                                "/api/v1/admin/stock-transfers", "/api/v1/admin/stock-transfers/**",
                                "/api/v1/admin/service-requests/**", "/api/v1/admin/reports/**",
                                "/api/v1/admin/dashboard/**", "/api/v1/admin/contact-requests/**",
                                "/api/v1/admin/notifications", "/api/v1/admin/notifications/**",
                                "/api/v1/admin/questions", "/api/v1/admin/questions/**")
                        .hasAnyRole(STAFF, BRANCH_MANAGER, ADMIN)
                        .requestMatchers("/api/v1/admin/**").hasRole(ADMIN)
                        .requestMatchers("/api/v1/branch/**").hasRole(BRANCH_MANAGER)
                        .requestMatchers("/api/v1/**").authenticated()
                        .anyRequest().denyAll()
                )
                .addFilterAfter(new PasswordChangeRequiredFilter(errorWriter), BearerTokenAuthenticationFilter.class)
                .addFilterAfter(new AuditLogFilter(auditLogService, jsonMapper), PasswordChangeRequiredFilter.class);
        return http.build();
    }

    @Bean
    public PasswordEncoder passwordEncoder() {
        return new BCryptPasswordEncoder();
    }
}
