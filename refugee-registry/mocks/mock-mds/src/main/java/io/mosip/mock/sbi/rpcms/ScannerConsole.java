package io.mosip.mock.sbi.rpcms;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileDescriptor;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.util.Locale;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.regex.Pattern;

import io.mosip.mock.sbi.SBIConstant;
import io.mosip.mock.sbi.util.ApplicationPropertyHelper;
import io.mosip.mock.sbi.util.FileHelper;

/**
 * RPCMS PATCH 3 of 3 (not MOSIP code): the scanner asks, in its terminal, whose
 * finger, face or iris is on it.
 *
 * A mock scanner has nobody in front of it. When it runs in a terminal
 * (./run.sh scanner), every capture eSignet's login page asks for stops here
 * and the terminal asks for the ProGres ID of the person at the scanner. The
 * answer picks the MockMDS profile (that person's synthetic biometrics) for
 * this one capture. Enter alone means someone nobody enrolled ("Default").
 *
 * Without a terminal (docker without -t, or RPCMS_SCANNER_ASK=0) nothing
 * changes: the profile set through MockMDS's admin API is used, as in MOSIP's
 * MockMDS. ./run.sh esignet-check runs it that way.
 *
 * In a terminal, MockMDS's own log goes to /tmp/mock-mds.log so that it does
 * not bury the question.
 */
public final class ScannerConsole {

    public static final String LOG_FILE = "/tmp/mock-mds.log";
    /** Time kept back from eSignet's capture timeout for encrypting and answering. */
    private static final long MARGIN_MS = 4000;
    private static final Pattern ID = Pattern.compile("[A-Z0-9][A-Z0-9-]{0,49}");

    private static PrintStream tty;
    private static final BlockingQueue<String> answers = new LinkedBlockingQueue<>();
    private static final AtomicBoolean asking = new AtomicBoolean(false);

    private ScannerConsole() {
    }

    /** Called first thing in main(). Does nothing unless there is a terminal. */
    public static synchronized void start() {
        if (tty != null || "0".equals(System.getenv("RPCMS_SCANNER_ASK")) || System.console() == null)
            return;
        tty = new PrintStream(new FileOutputStream(FileDescriptor.out), true, StandardCharsets.UTF_8);
        try {
            PrintStream log = new PrintStream(new FileOutputStream(LOG_FILE, true), true, StandardCharsets.UTF_8);
            System.setOut(log);
            System.setErr(log);
        } catch (IOException ex) {
            tty.println("  (could not open " + LOG_FILE + ": MockMDS's log stays in this terminal)");
        }
        tty.println();
        tty.println("  ==============================================================");
        tty.println("   MOCK biometric scanner (MOSIP MockMDS) - not a real device.");
        tty.println("   Every fingerprint, face and iris it sends is SYNTHETIC.");
        tty.println("  ==============================================================");
        tty.println("   Waiting for eSignet's login page (127.0.0.1:4501).");
        tty.println("   When someone presses Scan and Verify, this terminal asks who");
        tty.println("   is at the scanner: type their ProGres ID and press Enter.");
        tty.println("   Ctrl+C stops the scanner. MockMDS's log: " + LOG_FILE);
        tty.println();

        Thread reader = new Thread(ScannerConsole::readLines, "rpcms-scanner-console");
        reader.setDaemon(true);
        reader.start();
    }

    private static void readLines() {
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        try {
            String line;
            while ((line = in.readLine()) != null) {
                if (asking.get())
                    answers.offer(line);
                else if (!line.trim().isEmpty())
                    tty.println("  No scan has been asked for. Press Scan and Verify on eSignet's page first.");
            }
        } catch (IOException ex) {
            // the terminal went away
        }
        tty.println("  The terminal input closed: scans will time out. Restart with ./run.sh scanner");
    }

    /**
     * Who is at the scanner, for one capture.
     *
     * @param bioType  Finger, Face or Iris (what eSignet asked for)
     * @param endTime  when eSignet's capture times out (epoch ms)
     * @param fallback the profile set through the admin API
     * @return the profile to capture from, or null when nobody answered in time
     */
    public static String whoIsAtTheScanner(String bioType, long endTime, String fallback) {
        if (tty == null)
            return fallback;
        long deadline = endTime - MARGIN_MS;
        answers.clear();
        asking.set(true);
        try {
            tty.println();
            tty.println("  >> eSignet asks for " + describe(bioType) + " scan.");
            prompt(deadline);
            while (true) {
                long left = deadline - System.currentTimeMillis();
                if (left <= 0) {
                    tty.println();
                    tty.println("  No answer in time: the scan timed out. eSignet's page shows an error;");
                    tty.println("  press Scan and Verify again.");
                    return null;
                }
                String line = answers.poll(left, TimeUnit.MILLISECONDS);
                if (line == null)
                    continue;
                String id = line.trim().toUpperCase(Locale.ROOT);
                if (id.isEmpty()) {
                    tty.println("  Scanning someone nobody enrolled with UNHCR BIMS (it will not match).");
                    return SBIConstant.PROFILE_DEFAULT;
                }
                if (!ID.matcher(id).matches()) {
                    tty.println("  '" + line.trim() + "' is not a ProGres ID (letters, digits and '-').");
                    prompt(deadline);
                    continue;
                }
                if (!enrolled(id)) {
                    tty.println("  " + id + " is not enrolled with UNHCR BIMS: scanning an unknown person (it will not match).");
                    return SBIConstant.PROFILE_DEFAULT;
                }
                tty.println("  Scanning " + id + " ... sent to eSignet, encrypted for UNHCR BIMS.");
                return id;
            }
        } catch (InterruptedException ex) {
            Thread.currentThread().interrupt();
            return null;
        } finally {
            asking.set(false);
        }
    }

    private static void prompt(long deadline) {
        long seconds = Math.max(0, (deadline - System.currentTimeMillis()) / 1000);
        tty.print("     Who is at the scanner? ProGres ID (Enter = someone not enrolled), "
                + seconds + " s: ");
        tty.flush();
    }

    private static String describe(String bioType) {
        if (SBIConstant.MOSIP_BIOMETRIC_TYPE_FACE.equalsIgnoreCase(bioType))
            return "a FACE";
        if (SBIConstant.MOSIP_BIOMETRIC_TYPE_IRIS.equalsIgnoreCase(bioType))
            return "an IRIS (eye)";
        return "a FINGERPRINT";
    }

    /** Enrolled = the image has a synthetic profile for this ID (mocks/mock-mds/Dockerfile). */
    private static boolean enrolled(String id) {
        if (SBIConstant.PROFILE_DEFAULT.equalsIgnoreCase(id))
            return false;
        try {
            String root = FileHelper.getCanonicalPath()
                    + ApplicationPropertyHelper.getPropertyKeyValue(SBIConstant.MOSIP_PROFILE_FOLDER_PATH);
            return new File(root + File.separator + id + File.separator + SBIConstant.PURPOSE_AUTH).isDirectory();
        } catch (IOException ex) {
            return false;
        }
    }
}
