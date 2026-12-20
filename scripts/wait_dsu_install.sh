#!/system/bin/sh
echo "Waiting for DynamicSystemInstallationService to finish..."
n=0
while [ $n -lt 180 ]; do
  n=$((n+1))
  if [ -f /metadata/gsi/dsu/dsu/complete ]; then
    echo "DSU install COMPLETE at tick $n!"
    break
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
echo "DSU_V9_READY_TO_REBOOT"
