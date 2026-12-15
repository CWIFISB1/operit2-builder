# Private APK retrieval for an owner verification run

When `publish_release=false`, the verification branch encrypts the two APKs with the public certificate in `scripts/o2_device_recipient.crt`, uploads only the CMS ciphertext as a one-day Actions artifact, and removes the plaintext files first. The matching private key is kept outside GitHub and is required to decrypt the artifact. The `publish_release=true` path is unchanged and is the only path that creates a public Release.
