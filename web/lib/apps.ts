// Where the Android apps are downloaded from. The release workflow (.github/workflows/release-apk.yml)
// always names the files the same, so these links get the newest build.
export const REPO = "https://github.com/silham/teal-titans-uom";
export const RELEASES = `${REPO}/releases`;
export const PATIENT_APK = `${RELEASES}/latest/download/pharmalens-patient.apk`;
export const SCANNER_APK = `${RELEASES}/latest/download/pharmalens-scanner.apk`;
