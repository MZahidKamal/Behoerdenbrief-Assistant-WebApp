/** Props of {@link ProgressBar}. */
export type ProgressBarProps = {
  /** How full the bar is, from 0 to 100. */
  filledPercent: number;
  /** The id of the text that says the same value in words. */
  labelId: string;
};

/**
 * A bar that shows a share, for example the letters used this month
 * (UI_DESIGN §9.2 "Progress"). The page always shows the value as text too,
 * and that text names the bar.
 *
 * @param props - See {@link ProgressBarProps}.
 * @returns The bar element.
 */
export function ProgressBar({ filledPercent, labelId }: ProgressBarProps) {
  return (
    <div
      role="progressbar"
      aria-labelledby={labelId}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(filledPercent)}
      className="h-2 w-full overflow-hidden rounded-full bg-[color-mix(in_srgb,var(--foreground)_12%,transparent)]"
    >
      <div
        data-slot="progress-bar-fill"
        className="h-full rounded-full bg-accent-text"
        style={{ width: `${filledPercent}%` }}
      />
    </div>
  );
}
