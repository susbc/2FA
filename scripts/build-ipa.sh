#!/usr/bin/env bash
# Build a physical-device archive with no Apple signing credentials.
set -euo pipefail
cd "$(dirname "$0")/.."
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

# Flet 0.85.3 targets iOS 13 by default. mobile_scanner 6 requires iOS 15.5.
# Patch a private copy so neither the Flet cache nor other builds are affected.
template="$work/flet-build-template.zip"
curl --fail --silent --show-error --location --retry 3 \
  https://github.com/flet-dev/flet/releases/download/v0.85.3/flet-build-template.zip -o "$template"
echo "d2db01b9ffccb64dd9253afd5bbfa36330168d3bf3a28b085203b5c9c718657e  $template" | shasum -a 256 -c -
unzip -q "$template" -d "$work"
ios="$work/build/{{cookiecutter.out_dir}}/ios"
sed -i '' "s/platform :ios, '13.0'/platform :ios, '15.5'/" "$ios/Podfile"
sed -i '' "s/IPHONEOS_DEPLOYMENT_TARGET = 13.0;/IPHONEOS_DEPLOYMENT_TARGET = 15.5;/g" \
  "$ios/Runner.xcodeproj/project.pbxproj"
grep -q "platform :ios, '15.5'" "$ios/Podfile"
grep -q 'IPHONEOS_DEPLOYMENT_TARGET = 15.5;' "$ios/Runner.xcodeproj/project.pbxproj"

# Make the Xcode product name predictable without changing the bundle ID.
flet build ipa --artifact Runner --template "$work/build" --no-rich-output --skip-flutter-doctor -v

# Flutter's --no-codesign flow produces an archive without an exported IPA.
app=build/flutter/build/ios/archive/Runner.xcarchive/Products/Applications/Runner.app
test -d "$app"
test "$(/usr/libexec/PlistBuddy -c 'Print :DTPlatformName' "$app/Info.plist")" = iphoneos
xcrun lipo "$app/Runner" -verify_arch arm64
for name in App Flutter serious_python_darwin; do
  binary="$app/Frameworks/$name.framework/$name"
  xcrun lipo -info "$binary"
  xcrun lipo "$binary" -verify_arch arm64
done
mkdir -p "$work/Payload" build/ipa
ditto --norsrc "$app" "$work/Payload/Runner.app"
ditto -c -k --norsrc --keepParent "$work/Payload" "$work/unsigned.ipa"
if ! python scripts/verify_ipa.py "$work/unsigned.ipa"; then
  if [[ "${GITHUB_ACTIONS:-}" == true ]]; then
    mv "$work/unsigned.ipa" build/ipa/validation-failure.zip
  fi
  exit 1
fi
mv "$work/unsigned.ipa" build/ipa/two-fa-authenticator-ios-unsigned.ipa
