FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates openssl && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# The official Moomoo CLI is installed by a verified release script. Skip with --build-arg INSTALL_MOOMOO_CLI=0.
ARG INSTALL_MOOMOO_CLI=1
RUN if [ "$INSTALL_MOOMOO_CLI" = "1" ]; then curl -fsSL https://raw.githubusercontent.com/MoomooOpen/moomoo-cli/main/scripts/install.sh | INSTALL_DIR=/usr/local/bin sh; fi
COPY alpha_pulse ./alpha_pulse
COPY config ./config
COPY agents ./agents
COPY skills ./skills
COPY qoder ./qoder
COPY tests ./tests
COPY pytest.ini .
RUN useradd -m -u 10001 pulse && mkdir -p /data /home/pulse/.moomoo && chown -R pulse /data /home/pulse/.moomoo
USER pulse
ENV AP_DB=/data/alpha_pulse.db AP_REPORTS=/data/reports AP_INBOX=/data/inbox
EXPOSE 8080
CMD ["python", "-m", "uvicorn", "--factory", "alpha_pulse.server:create_app", "--host", "0.0.0.0", "--port", "8080"]
