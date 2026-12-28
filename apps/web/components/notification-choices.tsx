"use client";

import { useEffect, useState } from "react";
import { LockOutlined } from "@ant-design/icons";
import {
  Alert,
  App,
  Button,
  Divider,
  Switch,
  TimePicker,
  Tooltip,
  Typography,
} from "antd";
import type { PushPreferences, QuietHours } from "@dw/contracts";
import { InfoTip } from "@dw/ui";
import { TIME_ZONE, TIME_ZONE_LABEL, toPickerTime } from "../lib/dates";
import { errorMessage } from "../lib/error-message";
import {
  notificationKindLabel,
  REQUIRED_REASON,
} from "../lib/notification-kinds/registry";
import { apiClient } from "../lib/session";

/** What quiet hours are when first turned on. */
export const DEFAULT_QUIET: QuietHours = {
  starts: "22:00",
  ends: "07:00",
  time_zone: TIME_ZONE,
};

/**
 * "Thông báo": which kinds of notice ring this person's
 * devices, and a quiet time each day. The inbox keeps every notice whatever
 * is chosen; this decides only the push. A kind its context marks required
 * is shown on and locked, its reason a tap or a key away. Quiet hours are Vietnam's
 * time, like every time on these pages.
 */
export function NotificationChoices({ open }: { open: boolean }) {
  const { message } = App.useApp();
  const [prefs, setPrefs] = useState<PushPreferences | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [saving, setSaving] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setProblem(null);
    apiClient()
      .pushPreferences()
      .then(setPrefs)
      .catch((error: unknown) => setProblem(errorMessage(error)));
  }, [open]);

  const save = async (what: string, act: () => Promise<void>) => {
    setSaving(what);
    setProblem(null);
    try {
      await act();
      setPrefs(await apiClient().pushPreferences());
      void message.success("Đã lưu");
    } catch (error) {
      setProblem(errorMessage(error));
    } finally {
      setSaving(null);
    }
  };

  const setQuiet = (quiet: QuietHours | null) =>
    save("quiet", () =>
      quiet ? apiClient().setQuietHours(quiet) : apiClient().removeQuietHours(),
    );

  if (prefs === null)
    return problem ? <Alert type="error" showIcon title={problem} /> : null;

  const quiet = prefs.quiet;
  return (
    <div className="flex flex-col gap-2">
      <Divider className="my-1" />
      <Typography.Text strong>Loại thông báo</Typography.Text>
      {prefs.kinds.length === 0 ? (
        <Typography.Text>
          Chưa có thông báo nào gửi cho bạn ở đây.
        </Typography.Text>
      ) : (
        prefs.kinds.map((kind) => {
          const label = notificationKindLabel(kind.code);
          const reason = kind.required ? REQUIRED_REASON[kind.required] : null;
          return (
            <div
              key={kind.code}
              className="flex items-center justify-between gap-3"
            >
              <span className="flex items-center gap-1">
                <Typography.Text>{label}</Typography.Text>
                {reason ? (
                  <Tooltip title={reason} trigger={["hover", "click", "focus"]}>
                    <Button
                      type="text"
                      size="small"
                      shape="circle"
                      icon={<LockOutlined aria-hidden />}
                      aria-label={`Không tắt được: ${reason}`}
                    />
                  </Tooltip>
                ) : null}
              </span>
              <Switch
                checked={kind.push}
                disabled={reason !== null}
                loading={saving === kind.code}
                aria-label={label}
                onChange={(on) =>
                  void save(kind.code, () =>
                    apiClient().setPushKind(kind.code, on),
                  )
                }
              />
            </div>
          );
        })
      )}
      <Divider className="my-1" />
      <div className="flex items-center justify-between gap-3">
        <span className="flex items-center gap-1">
          <Typography.Text strong>Giờ im lặng</Typography.Text>
          <InfoTip label="Giờ im lặng là gì">
            Theo {TIME_ZONE_LABEL}. Thông báo trong giờ này vẫn vào hộp thông
            báo, và chỉ báo lên thiết bị khi hết giờ im lặng. Việc phải duyệt
            cũng chờ đến hết giờ.
          </InfoTip>
        </span>
        <Switch
          checked={quiet !== null}
          loading={saving === "quiet"}
          aria-label="Giờ im lặng"
          onChange={(on) => void setQuiet(on ? DEFAULT_QUIET : null)}
        />
      </div>
      {quiet ? (
        <div className="flex flex-wrap items-center gap-2">
          <span>Từ</span>
          <TimePicker
            aria-label="Bắt đầu im lặng"
            format="HH:mm"
            minuteStep={15}
            needConfirm={false}
            allowClear={false}
            inputReadOnly
            value={toPickerTime(quiet.starts)}
            onChange={(value) =>
              value &&
              void setQuiet({ ...quiet, starts: value.format("HH:mm") })
            }
          />
          <span>đến</span>
          <TimePicker
            aria-label="Hết im lặng"
            format="HH:mm"
            minuteStep={15}
            needConfirm={false}
            allowClear={false}
            inputReadOnly
            value={toPickerTime(quiet.ends)}
            onChange={(value) =>
              value && void setQuiet({ ...quiet, ends: value.format("HH:mm") })
            }
          />
        </div>
      ) : null}
      {problem ? <Alert type="error" showIcon title={problem} /> : null}
    </div>
  );
}
