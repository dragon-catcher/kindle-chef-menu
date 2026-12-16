#!/bin/sh
# Name: Menu Auto
# DontUseFBInk

if [ "$1" != "--worker" ]; then
    nohup /bin/sh "$0" --worker </dev/null >/dev/null 2>&1 &
    exit 0
fi

trap '' HUP
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:$PATH"
export TZ="PST8PDT,M3.2.0,M11.1.0"

URL="https://raw.githubusercontent.com/dragon-catcher/kindle-chef-menu/menu-image/latest_menu.png"
SLEEP_SEC=3600
QUIET_START_HOUR=1   # 美国太平洋时间 01:00 开始夜间休眠
QUIET_END_HOUR=7     # 美国太平洋时间 07:00 结束夜间休眠
WAKE_MORNING_MIN=10  # 早上 07:10 唤醒（错开云端 07:07 首次出图）
FBINK="/mnt/us/libkh/bin/fbink"
BAT_FONT="/mnt/us/libkh/LXGWWenKai-Medium.ttf"
TMP_IMG="/tmp/menu_new.png"
LAST_IMG="/mnt/us/menu_last.png"
LOG="/mnt/us/menu_auto.log"
PIDFILE="/tmp/menu_auto.pid"
PWR_EVT="/tmp/menu_pwr_evt"
ONKEY_PID=""

HALL_FILE=""
for hf in \
    /sys/devices/system/wario_hall/wario_hall0/hall_enable \
    /sys/devices/platform/eink_hall/hall_enable \
    /sys/devices/system/heisenberg_hall/heisenberg_hall0/hall_enable \
    /sys/bus/platform/drivers/hall_sensor/rex_hall/hall_enable
do
    if [ -w "$hf" ]; then
        HALL_FILE="$hf"
        break
    fi
done

ONKEY_DEV=""
for ev in /sys/class/input/event*; do
    [ -r "$ev/device/name" ] || continue
    case "$(cat "$ev/device/name" 2>/dev/null)" in
        *onkey*|*power*|*pwr*)
            CAND="/dev/input/$(basename "$ev")"
            if [ -r "$CAND" ]; then
                ONKEY_DEV="$CAND"
                break
            fi
            ;;
    esac
done

set_hall_sensor() {
    [ -n "$HALL_FILE" ] && [ -w "$HALL_FILE" ] && echo "$1" > "$HALL_FILE" 2>/dev/null
}

if [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE" 2>/dev/null)" 2>/dev/null; then
    exit 0
fi
echo $$ > "$PIDFILE"

log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1" >> "$LOG"
}

strip_zero() {
    case "$1" in
        0?) echo "${1#0}" ;;
        *)  echo "$1" ;;
    esac
}

is_quiet_now() {
    CUR_H=$(strip_zero "$(date +%H)")
    [ "$CUR_H" -ge "$QUIET_START_HOUR" ] && [ "$CUR_H" -lt "$QUIET_END_HOUR" ]
}

calc_sleep_seconds() {
    CUR_H=$(strip_zero "$(date +%H)")
    CUR_M=$(strip_zero "$(date +%M)")
    CUR_S=$(strip_zero "$(date +%S)")
    CUR_SEC=$(( CUR_H * 3600 + CUR_M * 60 + CUR_S ))
    QUIET_START_SEC=$(( QUIET_START_HOUR * 3600 ))
    QUIET_END_SEC=$(( QUIET_END_HOUR * 3600 ))
    MORNING_WAKE_SEC=$(( QUIET_END_HOUR * 3600 + WAKE_MORNING_MIN * 60 ))

    if [ "$CUR_SEC" -ge "$QUIET_START_SEC" ] && [ "$CUR_SEC" -lt "$QUIET_END_SEC" ]; then
        SLEEP_OUT=$(( MORNING_WAKE_SEC - CUR_SEC ))
    else
        NEXT_SEC=$(( CUR_SEC + SLEEP_SEC ))
        if [ "$NEXT_SEC" -ge "$QUIET_START_SEC" ] && [ "$NEXT_SEC" -lt "$QUIET_END_SEC" ]; then
            SLEEP_OUT=$(( MORNING_WAKE_SEC - CUR_SEC ))
        elif [ "$NEXT_SEC" -ge 86400 ]; then
            NEXT_MOD=$(( NEXT_SEC - 86400 ))
            if [ "$NEXT_MOD" -ge "$QUIET_START_SEC" ] && [ "$NEXT_MOD" -lt "$QUIET_END_SEC" ]; then
                SLEEP_OUT=$(( 86400 + MORNING_WAKE_SEC - CUR_SEC ))
            else
                SLEEP_OUT="$SLEEP_SEC"
            fi
        else
            SLEEP_OUT="$SLEEP_SEC"
        fi
    fi

    [ "$SLEEP_OUT" -lt 60 ] && SLEEP_OUT=60
    echo "$SLEEP_OUT"
}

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

draw_menu_with_battery() {
    IMG_PATH="$1"
    BAT_VAL="$2"
    case "$BAT_VAL" in
        ''|*[!0-9]*) BAT_VAL="" ;;
    esac

    # 先在帧缓冲画底图（不立即刷新，避免二次闪烁）
    "$FBINK" -q -b -c -g "file=$IMG_PATH"

    # 在右上角预留区域（x=914..1032, y=60..86）叠加矢量电池图标与电量百分比
    if [ -n "$BAT_VAL" ]; then
        [ "$BAT_VAL" -gt 100 ] && BAT_VAL=100
        if [ "$BAT_VAL" -le 20 ]; then
            BAT_COLOR="BLACK"
        else
            BAT_COLOR="GRAY4"
        fi
        INNER_W=$(( 32 * BAT_VAL / 100 ))

        # 矢量电池图标（外框 38x20 + 内部挖白 + 正极触点 + 电量条）
        "$FBINK" -q -b -B "$BAT_COLOR" --cls=top=66,left=914,width=38,height=20
        "$FBINK" -q -b -B WHITE --cls=top=68,left=916,width=34,height=16
        "$FBINK" -q -b -B "$BAT_COLOR" --cls=top=71,left=953,width=3,height=10
        if [ "$INNER_W" -gt 0 ]; then
            "$FBINK" -q -b -B "$BAT_COLOR" --cls=top=69,left=917,width=$INNER_W,height=14
        fi

        # 电量百分比文字
        FONT_TO_USE=""
        if [ -r "$BAT_FONT" ]; then
            FONT_TO_USE="$BAT_FONT"
        elif [ -r /usr/java/lib/fonts/Caecilia_LT_65_Medium.ttf ]; then
            FONT_TO_USE="/usr/java/lib/fonts/Caecilia_LT_65_Medium.ttf"
        fi

        if [ -n "$FONT_TO_USE" ]; then
            "$FBINK" -q -b -O -C "$BAT_COLOR" -t "regular=$FONT_TO_USE,px=26,top=60,left=964,right=40" "${BAT_VAL}%"
        else
            "$FBINK" -q -b -O -C "$BAT_COLOR" -F IBM -S 2 -V -x 0 -y 0 -X 964 -Y 68 "${BAT_VAL}%"
        fi
    fi

    # 统一执行一次完整 GC16 刷新
    "$FBINK" -q -f -W GC16 -s
}

turn_off_frontlight() {
    lipc-set-prop com.lab126.powerd flIntensity 0 2>/dev/null
    [ -w /sys/devices/system/fl_tps6116x/fl_tps6116x0/fl_intensity ] && echo 0 > /sys/devices/system/fl_tps6116x/fl_tps6116x0/fl_intensity 2>/dev/null
    [ -w /sys/class/backlight/max77696-bl/brightness ] && echo 0 > /sys/class/backlight/max77696-bl/brightness 2>/dev/null
}

cleanup() {
    log "Exiting dashboard, restoring stock Kindle UI..."
    if [ -n "$ONKEY_PID" ]; then
        kill "$ONKEY_PID" 2>/dev/null
        wait "$ONKEY_PID" 2>/dev/null
        ONKEY_PID=""
    fi
    rm -f "$PIDFILE" "$PWR_EVT"
    set_hall_sensor 1
    lipc-set-prop com.lab126.wifid enable 1 2>/dev/null
    lipc-set-prop com.lab126.powerd preventScreenSaver 0 2>/dev/null
    start lab126_gui 2>/dev/null
}
trap cleanup EXIT INT TERM

sleep 2
if [ -f "$LOG" ] && [ "$(wc -c < "$LOG" 2>/dev/null || echo 0)" -gt 65536 ]; then
    : > "$LOG"
fi
log "=== Menu Auto started (interval=${SLEEP_SEC}s, hall=${HALL_FILE:-none}, onkey=${ONKEY_DEV:-none}) ==="

set_hall_sensor 0
lipc-set-prop com.lab126.powerd preventScreenSaver 1 2>/dev/null
stop lab126_gui 2>/dev/null
sleep 3

if [ -s "$LAST_IMG" ]; then
    INIT_BAT=$(get_battery)
    draw_menu_with_battery "$LAST_IMG" "$INIT_BAT"
    log "Drew cached menu immediately (bat=${INIT_BAT}%)"
fi

if [ -w /sys/class/rtc/rtc1/wakealarm ]; then
    RTC="/sys/class/rtc/rtc1/wakealarm"
elif [ -w /sys/class/rtc/rtc0/wakealarm ]; then
    RTC="/sys/class/rtc/rtc0/wakealarm"
else
    RTC=""
fi
log "Using RTC: ${RTC:-none}"

while true; do
    if [ -f "$LOG" ] && [ "$(wc -c < "$LOG" 2>/dev/null || echo 0)" -gt 65536 ]; then
        : > "$LOG"
    fi

    turn_off_frontlight

    if is_quiet_now; then
        log "Quiet hours (${QUIET_START_HOUR}:00-${QUIET_END_HOUR}:00), skipping WiFi & refresh"
    else
        lipc-set-prop com.lab126.wifid enable 1 2>/dev/null
        i=0
        CONNECTED=0
        while [ "$i" -lt 35 ]; do
            STATE=$(lipc-get-prop com.lab126.wifid cmState 2>/dev/null)
            if [ "$STATE" = "CONNECTED" ]; then
                CONNECTED=1
                break
            fi
            sleep 1
            i=$((i + 1))
        done
        BAT=$(get_battery)
        log "WiFi connected=$CONNECTED (waited ${i}s), battery=${BAT}%"

        if [ "$CONNECTED" -eq 1 ]; then
            sleep 2
            rm -f "$TMP_IMG"
            FETCH_URL="${URL}?t=$(date +%s)"
            RC=1
            if command -v curl >/dev/null 2>&1; then
                curl -fsSL -k --connect-timeout 15 --max-time 30 -o "$TMP_IMG" "$FETCH_URL"
                RC=$?
            else
                wget --no-check-certificate -q -O "$TMP_IMG" "$FETCH_URL"
                RC=$?
            fi
            if [ "$RC" -eq 0 ] && [ -s "$TMP_IMG" ]; then
                cp "$TMP_IMG" "$LAST_IMG"
                draw_menu_with_battery "$LAST_IMG" "$BAT"
                log "Menu refreshed OK (bat=${BAT}%)"
            else
                log "Fetch failed (rc=$RC), keeping cached menu"
            fi
        else
            log "WiFi timeout, keeping cached menu"
        fi
    fi

    lipc-set-prop com.lab126.wifid enable 0 2>/dev/null
    turn_off_frontlight
    sync
    sleep 1

    SLEEP_FOR=$(calc_sleep_seconds)
    EXIT_REQUESTED=0
    if [ -n "$RTC" ]; then
        NOW=$(date +%s)
        WAKE_AT=$((NOW + SLEEP_FOR))
        log "Suspending for ${SLEEP_FOR}s until $WAKE_AT (now=$NOW)"
        while true; do
            NOW=$(date +%s)
            REM=$((WAKE_AT - NOW))
            if [ "$REM" -le 30 ]; then
                break
            fi

            set_hall_sensor 0
            turn_off_frontlight
            echo 0 > "$RTC" 2>/dev/null
            echo "$WAKE_AT" > "$RTC" 2>/dev/null
            ALARM_CHECK=$(cat "$RTC" 2>/dev/null)
            if [ -z "$ALARM_CHECK" ] || [ "$ALARM_CHECK" = "0" ]; then
                log "RTC alarm verify failed, fallback to sleep ${REM}s"
                sleep "$REM"
                break
            fi

            rm -f "$PWR_EVT"
            ONKEY_PID=""
            if [ -n "$ONKEY_DEV" ] && [ -r "$ONKEY_DEV" ]; then
                dd if="$ONKEY_DEV" bs=16 count=1 of="$PWR_EVT" 2>/dev/null &
                ONKEY_PID=$!
                sleep 1
            fi

            sync
            echo mem > /sys/power/state

            AFTER=$(date +%s)
            if [ -n "$ONKEY_PID" ]; then
                sleep 1
                kill "$ONKEY_PID" 2>/dev/null
                wait "$ONKEY_PID" 2>/dev/null
                ONKEY_PID=""
            fi

            if [ -s "$PWR_EVT" ]; then
                log "Power button pressed at $AFTER (planned=$WAKE_AT), exiting..."
                EXIT_REQUESTED=1
                break
            fi

            if [ "$AFTER" -ge $((WAKE_AT - 30)) ]; then
                log "Woke up on schedule at $AFTER (planned=$WAKE_AT)"
                break
            fi

            if [ -z "$ONKEY_DEV" ]; then
                log "Early wake at $AFTER without onkey device (planned=$WAKE_AT), exiting..."
                EXIT_REQUESTED=1
                break
            fi

            log "Ignored non-power early wake at $AFTER (remaining=$((WAKE_AT - AFTER))s), resuming sleep"
        done

        if [ "$EXIT_REQUESTED" -eq 1 ]; then
            break
        fi
    else
        sleep "$SLEEP_FOR"
    fi
done
