# MOCK biometric scanner: MOSIP MockMDS

**This is a mock. There is no scanner.** It reads no finger, face or iris; it
sends SYNTHETIC records drawn from fictional ProGres IDs.

It is MOSIP's own reference simulator of a biometric device service,
**MockMDS 1.2.0.1-B3** from
[mosip/mosip-mock-services](https://github.com/mosip/mosip-mock-services)
(`MockMDS/`), speaking SBI 0.9.5 on `127.0.0.1:4501`, the address where
eSignet's login page looks for a scanner. It replaced our Python mock
(`refugee_mocks/sbi.py`) on 16 Dec 2026, because MockMDS behaves like a
certified device: it signs every capture with its device key and encrypts it
under the identity system's certificate.

Licence: **MPL-2.0** (<https://www.mozilla.org/en-US/MPL/2.0/>). The files in
`src/` are MOSIP's, with the three changes below; the source of every file we
changed is here.

## How it fits

```
eSignet login page ──SBI 0.9.5──▶ MockMDS (127.0.0.1:4501)
   (officer's browser)              │ before each capture: log in, fetch the
                                    ▼ certificate (application.properties)
eSignet ──esignet-mock-plugin──▶ MOCK BIMS (refugee-mock-bims:8000)
                                  checks the device signature, decrypts,
                                  matches against the ID that was typed
```

Each person's synthetic biometrics are a MockMDS **profile**:
`Profile/<ProGres ID>/Auth/` holds `Left_Index.iso`, `Face.iso` and
`Left_Iris.iso`; `Default` is a person nobody enrolled.

## Who is at the scanner: the scanner's terminal

```bash
./run.sh scanner        # in a terminal of its own, after ./run.sh esignet
```

The scanner runs in the foreground. Each time someone presses **Scan and
Verify** on eSignet's page, the terminal asks:

```
  >> eSignet asks for a FINGERPRINT scan.
     Who is at the scanner? ProGres ID (Enter = someone not enrolled), 26 s:
```

Type the ProGres ID of the person at the scanner (that person's profile is
captured), or press Enter for someone nobody enrolled. No answer before eSignet
stops waiting (30 s, minus 4 s to encrypt and answer) is a capture timeout:
eSignet's page shows an error and the officer presses Scan and Verify again.
MockMDS's own log goes to `/tmp/mock-mds.log` inside the container. Ctrl+C
stops the scanner.

Without a terminal (`docker run` without `-t`, or `RPCMS_SCANNER_ASK=0`) the
scanner asks nothing and captures the profile set with MockMDS's
`POST /admin/profile`, as MOSIP's MockMDS does. `./run.sh esignet-check` starts
a scanner of its own that way.

## What we changed

| What | Why |
|---|---|
| **Patch 1**, `SBIServiceResponse.isValidBioSubtypeValues` | eSignet's page sends `"bioSubType": null` for a face; MockMDS refused every face capture (error 122). |
| **Patch 2**, `StringHelper.isAlphaNumericHyphenWithMinMaxLength` | eSignet passes its transaction ID (43 characters of base64url) to the scanner. MockMDS allowed only `[a-zA-Z0-9-]`, so every ID containing `_` (about half) failed with error 112. Now `[a-zA-Z0-9_-]`. |
| **Patch 3**, new class `rpcms/ScannerConsole`, called from `TestMockSBI.main` and the Auth capture in `SBIServiceResponse` | The terminal question above. Without a terminal nothing changes. |
| `Biometric Devices/*/Device*.json`: certification `L0` → `L1` | eSignet's page lists only devices certified `L1`; with `L0` it shows "Device Not Found". MockMDS's code only echoes this value. |
| `application.properties` | listens on every interface inside the container (compose publishes `127.0.0.1:4501` only); fetches the encryption certificate from the mock BIMS with mock credentials, not from MOSIP's public test server; stream-image entries removed. |
| `pom.xml` | dependencies unchanged except `lombok` pinned (was `RELEASE`); git-commit-id, javadoc, sources, gpg and copy-resources plugins and the Sonatype / danubetech repositories removed; `--add-exports java.base/sun.security.rsa` for MOSIP's legacy `CryptoUtility`. |

Find the code changes with `grep -rn "RPCMS PATCH" src`.

## What we left out of MOSIP's download

* `Profile/` (MOSIP's sample biometric records) and every `Stream Image/`
  (live-preview images, one of them a photograph of a person; Auth devices
  never stream). Our profiles are generated at build time.
* `files/sdkDependeny/`: Neurotechnology iris SDK DLLs and licence files,
  Windows-only and never loaded by MockMDS's code.
* `target/` (prebuilt jars, 146 MB of dependencies), `packets/`,
  `PreRegPacketStore/`, the Windows and shell run scripts.

The device keys in `Biometric Devices/*/Keys/*.p12` are **MOSIP's published
test keys**, with their passwords in `application.properties`. They sign mock
captures only. Never use them for anything real.

## Build

`./run.sh esignet` builds it (`docker-compose.esignet.yaml`, service
`mock-mds`, which `up` does not start: it is in the `scanner` profile). By hand, from
`refugee-registry/`:

```bash
docker build -f mocks/mock-mds/Dockerfile -t refugee-mock-mds:local mocks
```

The stages are:

1. Maven compiles the patched source; dependencies come from Maven Central.
2. `refugee_mocks/biometric_samples.py` writes one profile per individual in
   `data/progres_individuals.json`, plus `Default`.
3. `verify/VerifyProfiles.java` decodes every record with MOSIP's
   `biometrics-util` (ISO 19794-4/5/6:2011, down to the picture). A failure
   fails the build.
4. The runtime image is a Java 11 JRE, running as a non-root user, about
   460 MB (the JRE and ~150 MB of MOSIP's Java libraries).

After adding people to `progres_individuals.json`, rebuild (`./run.sh
esignet`) and restart `./run.sh scanner` so the scanner has their profiles.
