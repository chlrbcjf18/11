set -e
SP=/tmp/claude-0/s/066744567833/scratchpad; A=$SP/apk; BT=$SP/sdk/android-14; AJ=$SP/sdk/android-34/android.jar
rm -rf $A/out; mkdir -p $A/out/cls
$BT/aapt2 compile --dir $A/res -o $A/out/res.zip
$BT/aapt2 link -o $A/out/base.apk -I $AJ --manifest $A/AndroidManifest.xml -A $A/assets $A/out/res.zip -0 json
javac -nowarn -source 8 -target 8 -classpath $AJ -d $A/out/cls $A/src/kr/study/tomokgisa/*.java 2>&1 | grep -v "JAVA_TOOL_OPTIONS\|warning: \[options\]" || true
java -cp $BT/lib/d8.jar com.android.tools.r8.D8 --min-api 24 --lib $AJ --output $A/out $(find $A/out/cls -name '*.class') 2>&1 | grep -v JAVA_TOOL_OPTIONS || true
(cd $A/out && zip -q -j base.apk classes.dex)
$BT/zipalign -f 4 $A/out/base.apk $A/out/aligned.apk
[ -f $SP/keys/tomok.jks ] || { mkdir -p $SP/keys; keytool -genkeypair -keystore $SP/keys/tomok.jks -storepass tomokgisa -keypass tomokgisa -alias tomok -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=tomok-gisa" 2>&1 | grep -v JAVA_TOOL_OPTIONS || true; }
java -jar $BT/lib/apksigner.jar sign --ks $SP/keys/tomok.jks --ks-pass pass:tomokgisa --key-pass pass:tomokgisa --out $SP/tomok-gisa.apk $A/out/aligned.apk 2>&1 | grep -v JAVA_TOOL_OPTIONS || true
java -jar $BT/lib/apksigner.jar verify --verbose $SP/tomok-gisa.apk 2>&1 | grep -E "Verifies|v[123] scheme" 
$BT/aapt2 dump badging $SP/tomok-gisa.apk | head -3
ls -la $SP/tomok-gisa.apk
