// Build-time check (RPCMS): every synthetic record the MOCK scanner will send
// must be readable by MOSIP's own ISO 19794 decoders (biometrics-util), down
// to the picture inside it. Run by the Dockerfile's "verify" stage; a failure
// fails the image build.
//
//   java -cp 'lib/*' VerifyProfiles.java Profile
import io.mosip.biometrics.util.ConvertRequestDto;
import io.mosip.biometrics.util.face.FaceBDIR;
import io.mosip.biometrics.util.face.FaceDecoder;
import io.mosip.biometrics.util.finger.FingerBDIR;
import io.mosip.biometrics.util.finger.FingerDecoder;
import io.mosip.biometrics.util.iris.IrisBDIR;
import io.mosip.biometrics.util.iris.IrisDecoder;

import java.awt.image.BufferedImage;
import java.io.File;
import java.nio.file.Files;

public class VerifyProfiles {

    static ConvertRequestDto request(String version, String modality, byte[] iso) {
        ConvertRequestDto dto = new ConvertRequestDto();
        dto.setVersion(version);
        dto.setModality(modality);
        dto.setPurpose("Auth");
        dto.setInputBytes(iso);
        dto.setOnlyImageInformation(0);
        return dto;
    }

    static String check(File file) throws Exception {
        byte[] iso = Files.readAllBytes(file.toPath());
        String name = file.getName();
        long length;
        BufferedImage image;
        if (name.equals("Left_Index.iso")) {
            ConvertRequestDto dto = request("ISO19794_4_2011", "Finger", iso);
            FingerBDIR bdir = FingerDecoder.getFingerBDIR(dto);
            length = bdir.getRecordLength();
            image = FingerDecoder.convertFingerISOToBufferedImage(dto);
        } else if (name.equals("Face.iso")) {
            ConvertRequestDto dto = request("ISO19794_5_2011", "Face", iso);
            FaceBDIR bdir = FaceDecoder.getFaceBDIR(dto);
            length = bdir.getRecordLength();
            image = FaceDecoder.convertFaceISOToBufferedImage(dto);
        } else if (name.equals("Left_Iris.iso")) {
            ConvertRequestDto dto = request("ISO19794_6_2011", "Iris", iso);
            IrisBDIR bdir = IrisDecoder.getIrisBDIR(dto);
            length = bdir.getRecordLength();
            image = IrisDecoder.convertIrisISOToBufferedImage(dto);
        } else {
            throw new IllegalStateException("unexpected file " + file);
        }
        if (length != iso.length)
            throw new IllegalStateException(file + ": record length " + length + " but file is " + iso.length);
        if (image == null || image.getWidth() < 32 || image.getHeight() < 32)
            throw new IllegalStateException(file + ": no picture decoded");
        return image.getWidth() + "x" + image.getHeight();
    }

    public static void main(String[] args) throws Exception {
        File[] people = new File(args[0]).listFiles(File::isDirectory);
        int records = 0;
        String sizes = "";
        for (File person : people) {
            File[] files = new File(person, "Auth").listFiles();
            if (files == null || files.length != 3)
                throw new IllegalStateException(person + ": expected 3 records");
            for (File f : files) {
                String size = check(f);
                if (records < 3) sizes += " " + f.getName() + "=" + size;
                records++;
            }
        }
        System.out.println("OK: " + records + " records in " + people.length
                + " profiles decode with MOSIP biometrics-util;" + sizes);
    }
}
