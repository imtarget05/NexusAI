FROM clamav/clamav-debian@sha256:cae7b04f62d66416f2355847b4b300df1d6c18244a15cc6ec1733665eafac9a4

# Refresh Debian security updates from the pinned upstream base.
RUN apt-get update \
    && apt-get upgrade -y \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Use the upstream non-root entrypoint; the default entrypoint needs root to
# chown mounted signature volumes and edit config files at container startup.
USER clamav
ENTRYPOINT ["/init-unprivileged"]

# Keep the image health-aware when it is run outside the project Compose file.
HEALTHCHECK --interval=30s --timeout=10s --retries=5 --start-period=10m CMD clamdcheck.sh
