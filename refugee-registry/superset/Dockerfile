FROM apache/superset:6.1.0
USER root
RUN uv pip install --python /app/.venv/bin/python psycopg2-binary==2.9.11
USER superset
COPY bootstrap.py superset_config.py /opt/rpcms/
ENV SUPERSET_CONFIG_PATH=/opt/rpcms/superset_config.py
