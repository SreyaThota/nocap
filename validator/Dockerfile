# syntax=docker/dockerfile:1.7
# KoSIT validator + XRechnung configuration, pinned by version AND sha256.
# Changing a version means changing its checksum too; see validator/README.md.

# ---- stage 1: fetch and verify the official artifacts -------------------------
FROM alpine:3.24@sha256:f59abe656b692d901e184be3445e084786602108599d2a51d229c0f5a48c71bf AS fetch

ARG VALIDATOR_VERSION=1.6.3
ARG CONFIG_RELEASE=2026-08-31
ARG XRECHNUNG_VERSION=3.0.2

# ADD --checksum fails the build if the downloaded bytes do not match.
ADD --checksum=sha256:799e64befca97d4080e03608c80b85dd5a5ecc5f4ae4f35d1116ec2855b9a7c9 \
    https://github.com/itplr-kosit/validator/releases/download/v${VALIDATOR_VERSION}/validator-${VALIDATOR_VERSION}-standalone.jar \
    /fetch/validator.jar
ADD --checksum=sha256:2530cd107c414511c5d0462ec10f886910395abfca820db82e83d70bf01221a8 \
    https://github.com/itplr-kosit/validator-configuration-xrechnung/releases/download/v${CONFIG_RELEASE}/xrechnung-${XRECHNUNG_VERSION}-validator-configuration-${CONFIG_RELEASE}.zip \
    /fetch/config.zip

# ADD <url> writes files as root with mode 600; the runtime user is not root, so make them readable.
RUN mkdir /fetch/config && unzip -q /fetch/config.zip -d /fetch/config && rm /fetch/config.zip \
    && chmod -R a+rX /fetch

# ---- stage 2: compile the runner (javac only; nothing but its class files is kept) ---
# Same Java 17 as the runtime below. The runner is the API's way to ask KoSIT: validator/runner/.
FROM eclipse-temurin:17-jdk@sha256:856cb055a80d60ce4277600291550129b1d000c7c86a2dcbea28d1e89a36a105 AS runner

COPY runner/KositRunner.java /src/KositRunner.java
RUN javac --release 17 -Xlint:all -Werror -d /classes /src/KositRunner.java

# ---- stage 3: runtime (JRE only, no shell tools needed) ------------------------
FROM eclipse-temurin:17-jre@sha256:d5ba8a33c5ed157816c148ec3010926438430d197cd435324c9ef17fd86df75f

ARG VALIDATOR_VERSION=1.6.3
ARG CONFIG_RELEASE=2026-08-31
ARG XRECHNUNG_VERSION=3.0.2
LABEL org.opencontainers.image.title="nocap-validator" \
      org.opencontainers.image.description="KoSIT validator ${VALIDATOR_VERSION} with XRechnung ${XRECHNUNG_VERSION} configuration ${CONFIG_RELEASE}" \
      nocap.validator.version="${VALIDATOR_VERSION}" \
      nocap.config.release="${CONFIG_RELEASE}" \
      nocap.xrechnung.version="${XRECHNUNG_VERSION}"

# HIGH CVEs in glibc and shadow: Ubuntu has the fixes, the base image does not yet
# (docs/DECISIONS.md). Pebble is unused here and removed for its HIGH Go CVEs.
RUN apt-get update \
    && apt-get install -y --only-upgrade --no-install-recommends libc6 libc-bin locales libc-gconv-modules-extra passwd login.defs \
    && apt-get purge -y pebble && rm -rf /var/lib/apt/lists/*

COPY --from=fetch /fetch/validator.jar /opt/kosit/validator.jar
COPY --from=fetch /fetch/config /opt/kosit/config
COPY --from=runner /classes /opt/runner

# Never run as root. /in is mounted read-only, /out receives the reports. The runner
# (`java -cp /opt/runner KositRunner`) uses the same two paths, as tmpfs mounts only it can
# read: uid=10001,mode=0700 (tests/test_kosit_runner.py).
RUN useradd --system --uid 10001 --no-create-home validator \
    && mkdir -p /in /out && chown validator /out
USER validator
WORKDIR /out

# Exit code: 0 = all files acceptable, non-zero = at least one rejected (or an error).
# jansi (console colours) extracts a native .so and must be able to execute it. We run with
# /tmp mounted noexec, so give jansi its own tiny exec tmpfs at /jansi (see Makefile/validate.ps1).
ENTRYPOINT ["java", "-Djansi.tmpdir=/jansi", "-jar", "/opt/kosit/validator.jar", \
            "-s", "/opt/kosit/config/scenarios.xml", \
            "-r", "/opt/kosit/config", \
            "-o", "/out", "-h"]
