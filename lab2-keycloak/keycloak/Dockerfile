# Параметры сборки фиксируем заранее, чтобы реплики стартовали быстрее (start --optimized).
FROM quay.io/keycloak/keycloak:26.8.4
ENV KC_DB=postgres \
    KC_HEALTH_ENABLED=true \
    KC_METRICS_ENABLED=true \
    KC_HTTP_RELATIVE_PATH=/auth
RUN /opt/keycloak/bin/kc.sh build
COPY realm.json /opt/keycloak/data/import/realm.json
CMD ["start", "--optimized", "--import-realm"]
