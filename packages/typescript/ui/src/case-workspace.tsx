"use client";

import { useLayoutEffect, useState, type ReactNode } from "react";
import { ArrowRightOutlined } from "@ant-design/icons";
import { Button, Card, Flex, Grid, Steps, Tabs, theme, Typography } from "antd";
import { Icon } from "./icons";

/**
 * The case page as one workspace (Indigo prototype), in
 * place of one column of thirty stacked regions: the case's steps in words
 * with what to do next and why beside them, one "Cần chú ý" list, and the
 * rest in tabs by job whose default follows the case's state. These are the
 * frame only: every action inside keeps its own component, guard and
 * reason, so moving a block between tabs changes where it is, never what it
 * does. Shared by every context's case (one worker's order, another's
 * purchase); the tab the address names is the app's `useCaseTab`
 * (`apps/web/lib/use-case-tab.ts`): this package imports no framework.
 */

/** One step of the case, as the context's one progress says it. */
export interface CaseFlowStep {
  title: string;
  /** What the step is, drawn in its mark until it is done; its number where
   * there is none. */
  icon?: ReactNode;
  /** Under the title, short: where the step stands or when it ended. */
  time?: ReactNode;
  /** Opens (and, pressed again, closes) the step's detail. */
  onOpen?: () => void;
}

/**
 * The case's one progress (a second stepper repeated the
 * steps in other words, and the two disagreed), the current step marked,
 * each step's time under it, a step's detail opening under the steps on a
 * click; then, where no work of the step is drawn under it, "Việc tiếp
 * theo": the sentence that says what the step needs, and the step's own
 * controls (with their reasons) beside it.
 */
export function CaseFlow({
  label,
  steps,
  at,
  stopped,
  opened,
  detail,
  live,
  next,
  who,
  children,
  aside,
}: {
  /** The region's name, for a screen reader. */
  label: string;
  /** Empty while the steps load: "Việc tiếp theo" is drawn alone. */
  steps: readonly CaseFlowStep[];
  /** The current step's index; past the last means every step is done. */
  at: number;
  /** The case stopped at the current step (declined, closed). */
  stopped?: boolean;
  /** The step whose detail is open. */
  opened?: number | null;
  /** The open step's detail. */
  detail?: ReactNode;
  /** One line under the steps: what is running now. */
  live?: ReactNode;
  /** What the step needs, in one sentence; absent where the step's own work,
   * drawn under this, says it. */
  next?: ReactNode;
  /** Whose turn it is, when it is not obvious from `next`. */
  who?: ReactNode;
  /** The step's controls, each with its reason when it cannot be used. */
  children?: ReactNode;
  /** A control that ends the case (decline), apart from the main ones. */
  aside?: ReactNode;
}) {
  const { token } = theme.useToken();
  // Too narrow for the steps side by side (a phone, a page beside the
  // docked chat), and stacked they push "Việc tiếp theo" off the first
  // screenful: the step in one line instead.
  const [box, setBox] = useState<HTMLElement | null>(null);
  const md = Grid.useBreakpoint().md !== false;
  const wide = stepsFit(useWidth(box), steps.length) ?? md;
  const shown = Math.min(at, steps.length - 1);
  return (
    <Card size="small" aria-label={label} role="region">
      <Flex vertical gap={token.marginSM} ref={setBox}>
        {wide || !steps.length ? null : (
          <div>
            {/* The step's detail opens from its one line, as from the stepper. */}
            <Button
              type="text"
              size="small"
              className="self-start !px-0"
              aria-expanded={opened === shown}
              disabled={!steps[shown]!.onOpen}
              onClick={steps[shown]!.onOpen}
            >
              <Typography.Text strong>
                {at >= steps.length
                  ? `Đã xong ${steps.length} bước`
                  : next
                    ? `Bước ${shown + 1}/${steps.length}: ${steps[shown]!.title}${stopped ? " (đã dừng)" : ""}`
                    : // The step's work, right under this, carries its name.
                      `Đã xong ${shown}/${steps.length} bước`}
              </Typography.Text>
            </Button>
            <StepBars total={steps.length} at={at} stopped={stopped} />
          </div>
        )}
        {wide && steps.length ? (
          <Steps
            titlePlacement="vertical"
            current={shown}
            status={
              stopped ? "error" : at >= steps.length ? "finish" : "process"
            }
            // Each item's own onClick opens and closes its detail.
            // @rc-component/steps 1.2.3 still calls the stepper's handler
            // after it, and passes one only with an onChange: without this
            // a click threw "onClick is not a function".
            onChange={ignoreStepperChange}
            items={steps.map((step, index) => ({
              key: index,
              disabled: !step.onOpen,
              onClick: step.onOpen,
              icon: (
                <StepMark
                  state={
                    index < at
                      ? "done"
                      : index > at
                        ? "next"
                        : stopped
                          ? "stopped"
                          : "current"
                  }
                  opened={opened === index && index !== at}
                >
                  {step.icon ?? index + 1}
                </StepMark>
              ),
              title: (
                <span
                  // A title as wide as its step ran into the next
                  // ("Duyệt đơnGửi khách", 1440 px docked).
                  className="inline-block px-1"
                  style={{
                    color:
                      index === at
                        ? token.colorPrimaryText
                        : index < at
                          ? token.colorText
                          : token.colorTextTertiary,
                    fontSize: token.fontSize,
                    lineHeight: token.lineHeight,
                    fontWeight: index === at ? token.fontWeightStrong : 500,
                  }}
                  aria-current={index === at ? "step" : undefined}
                  aria-expanded={step.onOpen ? opened === index : undefined}
                >
                  {step.title}
                </span>
              ),
              // Words, not only the colour, carry where the case is.
              content:
                index === at && !stopped ? (
                  <>
                    <span className="sr-only">đang ở bước này</span>
                    {step.time}
                  </>
                ) : (
                  step.time
                ),
            }))}
            responsive={false}
          />
        ) : null}
        {live ? <div>{live}</div> : null}
        {detail ? <div>{detail}</div> : null}
        {next || who || aside ? (
          <Flex gap={token.marginSM} justify="space-between" align="start" wrap>
            <Flex vertical gap={token.marginXXS} className="min-w-0 flex-1">
              <Typography.Text strong>
                <ArrowRightOutlined aria-hidden className="me-1.5" />
                Việc tiếp theo
              </Typography.Text>
              {next ? <Typography.Text>{next}</Typography.Text> : null}
              {who ? (
                <Typography.Text type="secondary">{who}</Typography.Text>
              ) : null}
            </Flex>
            {aside ? <div className="shrink-0">{aside}</div> : null}
          </Flex>
        ) : null}
        {children ? <div>{children}</div> : null}
      </Flex>
    </Card>
  );
}

function ignoreStepperChange(): void {}

/** The room a step needs with its title under its mark. */
const STEP_PX = 80;

/**
 * Whether the steps fit the card's own width, not the window's: the docked
 * chat takes 380 px of the page without the window changing, and at 992 px
 * eight steps side by side were squeezed one letter a line.
 * `undefined` until measured (a server render, a test without layout): the
 * window's breakpoint answers then.
 */
function stepsFit(width: number | undefined, steps: number) {
  return width && steps ? width >= steps * STEP_PX : undefined;
}

type StepState = "done" | "current" | "next" | "stopped";

/**
 * A step's mark (bare numbers looked crude): what the step
 * is as an icon, ticked once done, ringed where the case is.
 */
function StepMark({
  state,
  opened,
  children,
}: {
  state: StepState;
  /** Looked at, not where the case is. */
  opened: boolean;
  children: ReactNode;
}) {
  const { token } = theme.useToken();
  const look = {
    done: { bg: token.colorPrimaryBg, fg: token.colorPrimary },
    current: { bg: token.colorPrimary, fg: token.colorTextLightSolid },
    next: { bg: token.colorFillSecondary, fg: token.colorTextTertiary },
    stopped: { bg: token.colorError, fg: token.colorTextLightSolid },
  }[state];
  const ring =
    state === "current"
      ? token.colorPrimaryBg
      : state === "stopped"
        ? token.colorErrorBg
        : opened
          ? token.colorPrimary
          : null;
  return (
    <span
      aria-hidden
      className="inline-flex items-center justify-center rounded-full"
      style={{
        width: token.controlHeight,
        height: token.controlHeight,
        background: look.bg,
        color: look.fg,
        fontSize: token.fontSizeLG,
        boxShadow: ring
          ? `0 0 0 ${opened ? token.lineWidthBold : token.sizeXS}px ${ring}`
          : undefined,
      }}
    >
      {state === "done" ? <Icon name="check" /> : children}
    </span>
  );
}

/** How far the case is, one bar a step, where the steps have no room. */
function StepBars({
  total,
  at,
  stopped,
}: {
  total: number;
  at: number;
  stopped?: boolean;
}) {
  const { token } = theme.useToken();
  return (
    <div aria-hidden className="mt-1 flex gap-1">
      {Array.from({ length: total }, (_, index) => (
        <span
          key={index}
          className="h-1.5 flex-1 rounded-full"
          style={{
            background:
              index < at
                ? token.colorPrimary
                : index > at
                  ? token.colorFillSecondary
                  : stopped
                    ? token.colorError
                    : token.colorPrimaryBorder,
            opacity: index === at && !stopped ? 0.55 : 1,
          }}
        />
      ))}
    </div>
  );
}

/** The element's content width, kept current as it resizes. */
function useWidth(el: HTMLElement | null): number | undefined {
  const [width, setWidth] = useState<number | undefined>(undefined);
  useLayoutEffect(() => {
    if (!el) return;
    const measure = () => setWidth(el.clientWidth);
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, [el]);
  return width;
}

export interface AttentionItem {
  key: string;
  /** What it asks of the person: a look (`info`), a decision (`warn`), a stop (`err`). */
  tone: "info" | "warn" | "err";
  icon: ReactNode;
  /** The fact, in one sentence. */
  title: ReactNode;
  /** What it means or who did it, under the fact. */
  text?: ReactNode;
  /** Where to go to act on it. */
  action?: ReactNode;
  /** Announced when it appears (a hold that blocks the next step). */
  status?: boolean;
}

/**
 * Every warning of the case in one short list, each with where to act:
 * in place of an alert per fact stacked down the page. Nothing to say,
 * nothing drawn.
 */
export function Attention({ items }: { items: AttentionItem[] }) {
  const { token } = theme.useToken();
  if (!items.length) return null;
  const look = {
    info: { bg: token.colorInfoBg, fg: token.colorInfoText },
    warn: { bg: token.colorWarningBg, fg: token.colorWarningText },
    err: { bg: token.colorErrorBg, fg: token.colorErrorText },
  };
  return (
    <Card size="small" title="Cần chú ý">
      <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
        {items.map((item) => (
          <li
            key={item.key}
            role={item.status ? "status" : undefined}
            className="flex items-start gap-2 px-3 py-2"
            style={{
              background: look[item.tone].bg,
              borderRadius: token.borderRadius,
            }}
          >
            <span aria-hidden style={{ color: look[item.tone].fg }}>
              {item.icon}
            </span>
            <span className="flex min-w-0 flex-1 flex-col gap-0.5">
              <Typography.Text strong>{item.title}</Typography.Text>
              {item.text ? (
                <Typography.Text>{item.text}</Typography.Text>
              ) : null}
            </span>
            {item.action ? (
              <span className="shrink-0">{item.action}</span>
            ) : null}
          </li>
        ))}
      </ul>
    </Card>
  );
}

export interface CaseTab<K extends string> {
  key: K;
  label: string;
  /** A count or a word beside the label: what waits inside. */
  badge?: string | number | null;
  /** The badge asks for action (warning tint) rather than counts. */
  urgent?: boolean;
  children: ReactNode;
}

/** The case's parts, one tab per job. */
export function CaseTabs<K extends string>({
  label,
  tabs,
  active,
  onPick,
}: {
  label: string;
  tabs: CaseTab<K>[];
  active: K;
  onPick: (key: K) => void;
}) {
  const { token } = theme.useToken();
  return (
    <Card size="small" styles={{ body: { paddingTop: 0 } }}>
      <Tabs
        aria-label={label}
        activeKey={active}
        onChange={(key) => onPick(key as K)}
        items={tabs.map((tab) => ({
          key: tab.key,
          label: (
            <span className="inline-flex items-center gap-1.5">
              {tab.label}
              {tab.badge !== null &&
              tab.badge !== undefined &&
              tab.badge !== "" ? (
                <span
                  className="px-1.5"
                  style={{
                    background: tab.urgent
                      ? token.colorWarningBg
                      : token.colorFillSecondary,
                    color: tab.urgent
                      ? token.colorWarningText
                      : token.colorTextSecondary,
                    borderRadius: token.borderRadiusSM,
                    fontSize: token.fontSizeSM,
                  }}
                >
                  {tab.badge}
                </span>
              ) : null}
            </span>
          ),
          children: <div className="flex flex-col gap-3">{tab.children}</div>,
        }))}
      />
    </Card>
  );
}
