# MOCK biometric scanner: MOSIP MockMDS (SBI 0.9.5), patched, with SYNTHETIC
# biometrics. Build context is mocks/ (it needs refugee_mocks/biometric_samples.py
# and data/progres_individuals.json too):
#
#   docker build -f mocks/mock-mds/Dockerfile -t refugee-mock-mds:local mocks
#
# (docker-compose.esignet.yaml does this.) See mocks/mock-mds/README.md.

# 1. Compile MockMDS from its (patched) source. Dependencies from Maven Central.
FROM maven:3.9-eclipse-temurin-11 AS build
WORKDIR /build
COPY mock-mds/pom.xml ./
RUN mvn -B -q dependency:go-offline
COPY mock-mds/src ./src
RUN mvn -B -q -o package -DskipTests

# 2. One profile per FICTIONAL ProGres individual, drawn from their ID, plus a
#    "Default" person nobody enrolled. The mock BIMS draws the same bytes.
FROM python:3.11-slim AS profiles
COPY refugee_mocks/biometric_samples.py /gen/biometric_samples.py
COPY data/progres_individuals.json /gen/progres_individuals.json
RUN python -I /gen/biometric_samples.py /out/Profile /gen/progres_individuals.json

# 3. Every record must decode with MOSIP's own ISO 19794 decoders.
FROM maven:3.9-eclipse-temurin-11 AS verify
COPY --from=build /build/target/lib /v/lib
COPY --from=profiles /out/Profile /v/Profile
COPY mock-mds/verify/VerifyProfiles.java /v/
WORKDIR /v
RUN java -cp 'lib/*' VerifyProfiles.java Profile | tee /v/verified.txt

# 4. Run it.
FROM eclipse-temurin:11-jre
# A user of its own; --chown on each COPY (a RUN chown -R would copy every file
# into one more layer and double the image).
RUN useradd --system --no-create-home mds
WORKDIR /mds
COPY --chown=mds --from=build /build/target/mock-mds.jar ./mock-mds.jar
COPY --chown=mds --from=build /build/target/lib ./lib
COPY --chown=mds ["mock-mds/Biometric Devices", "/mds/Biometric Devices"]
COPY --chown=mds --from=profiles /out/Profile ./Profile
COPY --chown=mds --from=verify /v/verified.txt ./VERIFIED.txt
COPY --chown=mds mock-mds/application.properties ./application.properties
RUN chown mds /mds
USER mds
ENV JAVA_TOOL_OPTIONS="-Xms64m -Xmx256m --add-exports=java.base/sun.security.rsa=ALL-UNNAMED"
EXPOSE 4501
# Auth devices (eSignet logs people in; nobody registers here). "JP2000" only
# selects the file names MockMDS reads (Left_Index.iso, not *_wsq.iso); the
# records hold PNG pictures and MockMDS sends them as they are.
CMD ["java", "-cp", "mock-mds.jar:lib/*", "io.mosip.mock.sbi.test.TestMockSBI", \
     "mosip.mock.sbi.device.purpose=Auth", \
     "mosip.mock.sbi.biometric.type=Biometric Device", \
     "mosip.mock.sbi.biometric.image.type=JP2000"]
