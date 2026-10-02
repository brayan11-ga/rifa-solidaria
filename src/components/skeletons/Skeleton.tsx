import type { CSSProperties } from "react";
import styles from "./Skeleton.module.css";

type SkeletonShape = "block" | "text" | "circle";

interface Props {
  shape?: SkeletonShape;
  width?: CSSProperties["width"];
  height?: CSSProperties["height"];
  className?: string;
}

export function Skeleton({ shape = "block", width, height, className }: Props) {
  const classes = [styles.skeleton, styles[shape], className].filter(Boolean).join(" ");
  return <span className={classes} style={{ width, height }} aria-hidden="true" />;
}

type SkeletonSize = Pick<Props, "width" | "height" | "className">;

export function SkeletonText({ width, height, className }: SkeletonSize) {
  return <Skeleton shape="text" width={width} height={height} className={className} />;
}

export function SkeletonButton({ width, height = 48, className }: SkeletonSize) {
  return <Skeleton width={width} height={height} className={className} />;
}
