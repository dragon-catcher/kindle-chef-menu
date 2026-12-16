#!/bin/sh
# Name: Menu Test
# DontUseFBInk

export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:$PATH"
export TZ="PST8PDT,M3.2.0,M11.1.0"
URL="https://raw.githubusercontent.com/dragon-catcher/kindle-chef-menu/menu-image/latest_menu.png"
FBINK="/mnt/us/libkh/bin/fbink"
BAT_FONT="/mnt/us/libkh/LXGWWenKai-Medium.ttf"
IMG="/tmp/menu.png"
LOG="/mnt/us/menu_test.log"

exec > "$LOG" 2>&1
echo "=== $(date) ==="
ls -la "$FBINK"

get_battery() {
    BAT=""
    if command -v gasgauge-info >/dev/null 2>&1; then
        BAT=$(gasgauge-info -s 2>/dev/null | tr -dc '0-9')
    fi
    if [ -z "$BAT" ] && [ -r /sys/devices/system/wario_battery/wario_battery0/battery_capacity ]; then
        BAT=$(cat /sys/devices/system/wario_battery/wario_battery0/battery_capacity 2>/dev/null | tr -dc '0-9')
    fi
    if [ -z "$BAT" ] && [ -r /sys/class/power_supply/max77696-battery/capacity ]; then
        BAT=$(cat /sys/class/power_supply/max77696-battery/capacity 2>/dev/null | tr -dc '0-9')
    fi
    echo "$BAT"
}

FETCH_URL="${URL}?t=$(date +%s)"
if command -v curl >/dev/null 2>&1; then
    curl -fsSL -k --connect-timeout 15 --max-time 30 -o "$IMG" "$FETCH_URL"
else
    wget --no-check-certificate -q -O "$IMG" "$FETCH_URL"
fi
RC=$?
echo "download exit=$RC"

if [ "$RC" -eq 0 ] && [ -s "$IMG" ]; then
    BAT=$(get_battery)
    echo "battery=${BAT}%"
    case "$BAT" in
        ''|*[!0-9]*) BAT="" ;;
    esac

    "$FBINK" -q -b -c -g "file=$IMG"
    if [ -n "$BAT" ]; then
        [ "$BAT" -gt 100 ] && BAT=100
        if [ "$BAT" -le 20 ]; then
            BAT_COLOR="BLACK"
        else
            BAT_COLOR="GRAY4"
        fi
        INNER_W=$(( 32 * BAT / 100 ))
        "$FBINK" -q -b -B "$BAT_COLOR" --cls=top=66,left=914,width=38,height=20
        "$FBINK" -q -b -B WHITE --cls=top=68,left=916,width=34,height=16
        "$FBINK" -q -b -B "$BAT_COLOR" --cls=top=71,left=953,width=3,height=10
        if [ "$INNER_W" -gt 0 ]; then
            "$FBINK" -q -b -B "$BAT_COLOR" --cls=top=69,left=917,width=$INNER_W,height=14
        fi

        FONT_TO_USE=""
        if [ -r "$BAT_FONT" ]; then
            FONT_TO_USE="$BAT_FONT"
        elif [ -r /usr/java/lib/fonts/Caecilia_LT_65_Medium.ttf ]; then
            FONT_TO_USE="/usr/java/lib/fonts/Caecilia_LT_65_Medium.ttf"
        fi
        if [ -n "$FONT_TO_USE" ]; then
            "$FBINK" -q -b -O -C "$BAT_COLOR" -t "regular=$FONT_TO_USE,px=26,top=60,left=964,right=40" "${BAT}%"
        else
            "$FBINK" -q -b -O -C "$BAT_COLOR" -F IBM -S 2 -V -x 0 -y 0 -X 964 -Y 68 "${BAT}%"
        fi
    fi
    "$FBINK" -q -f -W GC16 -s
    echo "fbink exit=$?"
    sleep 15
else
    echo "Download failed"
fi
