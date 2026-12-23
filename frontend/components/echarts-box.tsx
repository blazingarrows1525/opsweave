"use client";

import * as echarts from "echarts";
import { useEffect, useRef } from "react";

const axis = {
  axisLine: { lineStyle: { color: "#6E7079" } },
  splitLine: { lineStyle: { color: ["#E0E6F1"] } },
};

// ECharts 6 moved the legend to the bottom, over rotated axis labels. These are the v5 defaults our charts
// were laid out for; importing "echarts/theme/v5" instead would bundle a second copy of ECharts.
echarts.registerTheme("opsweave", {
  legend: { top: 0, bottom: null },
  grid: { left: "10%", top: 60, bottom: 70 },
  line: { symbolSize: 4 },
  valueAxis: axis,
  categoryAxis: { ...axis, axisTick: { show: true } },
});

export function EChartsBox({
  option,
  height = 320,
}: {
  option: echarts.EChartsOption;
  height?: number;
}) {
  const ref = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    if (!ref.current) return;
    const chart = echarts.init(ref.current, "opsweave", { renderer: "canvas" });
    chart.setOption(option);
    const onResize = () => chart.resize();
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("resize", onResize);
      chart.dispose();
    };
  }, [option]);
  return <div ref={ref} style={{ width: "100%", height }} />;
}