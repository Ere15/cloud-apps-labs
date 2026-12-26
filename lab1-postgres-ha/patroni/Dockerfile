FROM postgres:18.7-trixie
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3-venv iproute2 \
 && rm -rf /var/lib/apt/lists/* \
 && python3 -m venv /opt/patroni \
 && /opt/patroni/bin/pip install --no-cache-dir "patroni[etcd3]==4.1.6" "psycopg[binary]==3.3.11"
ENV PATH="/opt/patroni/bin:$PATH" PATRONICTL_CONFIG_FILE=/etc/patroni/patroni.yml
COPY patroni.yml post_init.sh /etc/patroni/
USER postgres
ENTRYPOINT ["patroni", "/etc/patroni/patroni.yml"]
