#!/system/bin/sh
set -eu
ZIP="/storage/emulated/0/Download/xaga_warhol_13t_dsu.zip"
ls -lh "$ZIP"

echo "=== Wiping previous DSU slot ==="
gsi_tool wipe 2>&1 || true
sleep 2
df -h /data

echo "=== Launching VerificationActivity for DSU install ==="
am start-activity \
  -n com.android.dynsystem/.VerificationActivity \
  -a android.os.image.action.START_INSTALL \
  -d "file://$ZIP" \
  --el KEY_SYSTEM_SIZE 0 \
  --el KEY_USERDATA_SIZE 25769803776 \
  --ez KEY_ENABLE_WHEN_COMPLETED false

echo "=== Waiting for installation to start and complete ==="
n=0
while [ $n -lt 180 ]; do
  n=$((n+1))
  if [ -f /metadata/gsi/dsu/dsu/complete ]; then
    echo "DSU install COMPLETE at tick $n!"
    break
  fi
  if [ $n -eq 8 ]; then
    if [ -z "$(ls -A /data/gsi/dsu/dsu/ 2>/dev/null || true)" ]; then
      echo "NOT_STARTED_YET (screen may be locked or awaiting confirmation):"
      dumpsys activity activities | grep -E 'topResumedActivity|mResumedActivity' | head -n 4
      logcat -d | grep -iE 'DynamicSystem|VerificationActivity|InstallationAsyncTask' | tail -n 15
      exit 2
    fi
  fi
  if [ $((n % 10)) -eq 0 ]; then
    echo "tick $n: $(ls -lh /data/gsi/dsu/dsu/ 2>/dev/null | tr '\n' '; ')"
  fi
  sleep 2
done

gsi_tool status
if [ ! -f /metadata/gsi/dsu/dsu/complete ]; then
  echo "ERROR: DSU install did not finish!"
  logcat -d | grep -iE 'DynamicSystem|gsid|InstallationAsyncTask' | tail -n 30
  exit 1
fi

grep -q dsu_debug /metadata/vold/ksu/modules.rc || printf '\nservice dsu_debug /metadata/dsu_debug/run.sh\n    user root\n    group root\n    seclabel u:r:ksu:s0\n    oneshot\n    disabled\n\non post-fs-data\n    start dsu_debug\n' >> /metadata/vold/ksu/modules.rc
gsi_tool enable -s
echo "DNA_DSU_READY_TO_REBOOT"
