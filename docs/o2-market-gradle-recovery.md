# Flutter SDK plugin resolution on Android

Flutter includes its own Gradle build. Its plugin classpath does not inherit the app repositories. During Android CI, install the init script under the runner Gradle home, outside the source checkout. Only the Flutter SDK Gradle project gets the additional Maven Central mirror for JetBrains groups. Keep the Gradle Plugin Portal for other plugin markers. The wrapper, Kotlin versions, SDK checkout, cache identity and signing checks are unchanged.

Build-only validation must pass `publish_release=false` explicitly (the existing dispatch input defaults to true). The main Android job does not upload the signed APKs as Actions artifacts.
