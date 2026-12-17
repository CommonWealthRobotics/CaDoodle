# https://cdn.azul.com/zulu/bin/zulu17.56.15-ca-fx-jdk17.0.14-linux_aarch64.tar.gz
#   zulu17.56.15-ca-fx-jdk17.0.14-linux_aarch64.tar.gz
NAME=CaDoodle
VERSION=0.0.1
MAIN=com.commonwealthrobotics.Main

sudo apt install fuse3 libfuse2t64

if [[ -z "${VERSION_SEMVER}" ]]; then
  VERSION=4.0.4
else
  VERSION="${VERSION_SEMVER}"
fi

SCRIPT_DIR=$( cd -- "$( dirname -- "${BASH_SOURCE[0]}" )" &> /dev/null && pwd )

export ARCH=arm64
# JVM from jvm.json: download+install to the shared root and resolve JAVA_HOME
set -e
JVM_SCRIPTS=$SCRIPT_DIR/jvm
JVM_ARCHIVE=$(bash $JVM_SCRIPTS/getJdkArchiveFile.sh)
# One download serves both the local install and the shipped payload
if [ ! -f "$JVM_ARCHIVE" ]; then
  JVM_URL=$(bash $JVM_SCRIPTS/getJdkUrl.sh)
  echo "Downloading $JVM_URL"
  curl -fL --retry 3 -o "$JVM_ARCHIVE" "$JVM_URL"
fi
JDK_ARCHIVE_PATH=$PWD/$JVM_ARCHIVE bash $JVM_SCRIPTS/installJdk.sh
export JAVA_HOME=$(bash $JVM_SCRIPTS/getJdkHome.sh)

./gradlew shadowJar
echo "Test jar in: $SCRIPT_DIR"
DIR=$SCRIPT_DIR/CaDoodleUpdater/build/libs/
INPUT_DIR="$SCRIPT_DIR/input"
JAR_NAME=CaDoodleUpdater.jar
#$JAVA_HOME/bin/java -jar $DIR/$JAR_NAME
echo "Test jar complete"
ls -al $JAVA_HOME

cp "$JVM_ARCHIVE" "$DIR/"
cp CaDoodle-ApplicationInstall.zip $DIR/

ICON=$NAME.png
cp SourceIcon.png $ICON
rm -rf $SCRIPT_DIR/$NAME
rm -rf $SCRIPT_DIR/$NAME.AppDir
BUILDDIR=CaDoodleUpdater/build/libs/
TARGETJAR=CaDoodleUpdater.jar

$JAVA_HOME/bin/jpackage --input $BUILDDIR \
  --name $NAME \
  --main-jar $TARGETJAR \
  --main-class $MAIN \
  --type app-image \
  --app-version $VERSION \
  --java-options '--enable-preview -Dcom.sun.net.ssl.checkRevocation=false -Djava.security.revocation=false -Djava.security.egd=file:/dev/./urandom'

mkdir -p $SCRIPT_DIR/$NAME.AppDir/usr/
cp -r $SCRIPT_DIR/$NAME/* $SCRIPT_DIR/$NAME.AppDir/usr/

mkdir -p $NAME.AppDir/usr/share/applications
mkdir -p $NAME.AppDir/usr/share/icons/hicolor/256x256/apps

cat << EOF > $NAME.AppDir/$NAME.desktop
[Desktop Entry]
Name=$NAME
Exec=BowlerStudioUpdater-$ARCH.AppImage
Icon=$NAME
Type=Application
Categories=Utility
EOF

chmod 644 $NAME.AppDir/$NAME.desktop

ln -s usr/bin/$NAME  $SCRIPT_DIR/$NAME.AppDir/AppRun

chmod 755 $SCRIPT_DIR/$NAME.AppDir/usr/bin/$NAME
chmod 755 $SCRIPT_DIR/$NAME.AppDir/AppRun

cp $ICON $NAME.AppDir/usr/share/icons/hicolor/256x256/apps/$NAME.png
cp $ICON $NAME.AppDir/$NAME.png


# Step 2: Install AppImageTool (done once)
TOOL=appimagetool-aarch64.AppImage
if test -f $TOOL; then
	echo $TOOL exists
else
	wget https://github.com/AppImage/appimagetool/releases/download/continuous/$TOOL
	chmod +x $TOOL
fi

./$TOOL --appimage-extract-and-run $NAME.AppDir
echo "Testing executable:"
#./$NAME-$ARCH.AppImage one two
echo "Building .deb..."
rm -rf *.deb
$JAVA_HOME/bin/jpackage --input $BUILDDIR \
  --name $NAME \
  --main-jar $TARGETJAR \
  --main-class $MAIN \
  --type deb \
  --app-version $VERSION \
  --linux-shortcut \
  --icon $ICON \
  --copyright "Creative Commons" \
  --vendor CommonWealthRobotics \
  --linux-menu-group "Education;Graphics;Development;" \
  --java-options '--enable-preview -Dcom.sun.net.ssl.checkRevocation=false -Djava.security.revocation=false -Djava.security.egd=file:/dev/./urandom'
echo "Deb built!"

echo "Patching .deb dependencies..."
DEB_FILE=$(ls *.deb | head -1)
EXTRACT_DIR="deb_extract"
rm -rf $EXTRACT_DIR

# Extract the deb
dpkg-deb -R "$DEB_FILE" "$EXTRACT_DIR"
bash "$SCRIPT_DIR/.github/scripts/add-debian-launcher.sh" "$EXTRACT_DIR"

# Show original deps for CI logs
echo "Original Depends: $(grep '^Depends:' $EXTRACT_DIR/DEBIAN/control)"

# Replace with explicit minimal deps (all that a bundled-JVM app truly needs)
sed -i 's/^Depends:.*/Depends: libc6 (>= 2.17), libgcc-s1, libstdc++6/' "$EXTRACT_DIR/DEBIAN/control"

echo "Patched Depends:  $(grep '^Depends:' $EXTRACT_DIR/DEBIAN/control)"

# Repack
rm "$DEB_FILE"
fakeroot dpkg-deb -b "$EXTRACT_DIR" "$DEB_FILE"
rm -rf "$EXTRACT_DIR"

ls -al
rm -rf release
mkdir release
cp *.deb release/$NAME-Linux-$ARCH.deb
cp $NAME-aarch64.AppImage release/$NAME-Linux-$ARCH.AppImage
#sudo apt remove bowlerlauncher
#sudo dpkg -i *.deb
