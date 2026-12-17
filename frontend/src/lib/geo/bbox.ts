import type { LngLatBoundsLike, PaddingOptions } from "maplibre-gl";
import type { RegionLevel } from "./types";

export function bboxToBounds(
  bbox: [number, number, number, number]
): LngLatBoundsLike {
  return [
    [bbox[0], bbox[1]],
    [bbox[2], bbox[3]],
  ];
}

export function padBbox(
  bbox: [number, number, number, number],
  minSpan = 0.04
): [number, number, number, number] {
  const [w, s, e, n] = bbox;
  const dx = e - w;
  const dy = n - s;
  const padX = dx < minSpan ? (minSpan - dx) / 2 : 0;
  const padY = dy < minSpan ? (minSpan - dy) / 2 : 0;
  return [w - padX, s - padY, e + padX, n + padY];
}

export function getFitPadding(
  level: RegionLevel,
  isMobile: boolean
): PaddingOptions {
  if (isMobile) {
    return { top: 140, bottom: 90, left: 24, right: 24 };
  }
  switch (level) {
    case "state":
      return { top: 88, bottom: 48, left: 360, right: 410 };
    case "district":
      return { top: 96, bottom: 64, left: 365, right: 415 };
    case "mandal":
      return { top: 108, bottom: 72, left: 370, right: 420 };
    case "village":
      return { top: 120, bottom: 90, left: 380, right: 430 };
  }
}

export function getMaxZoomForLevel(level: RegionLevel): number {
  switch (level) {
    case "state":
      return 7.2;
    case "district":
      return 9.8;
    case "mandal":
      return 11.6;
    case "village":
      return 13.4;
  }
}
