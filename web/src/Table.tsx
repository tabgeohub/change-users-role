import { useLayoutEffect, useRef, type TableHTMLAttributes } from "react";

/** Keep mobile record labels aligned with the actual rendered column headings. */
export function Table({ children, ...props }: TableHTMLAttributes<HTMLTableElement>) {
  const ref = useRef<HTMLTableElement>(null);
  useLayoutEffect(() => {
    const table = ref.current;
    if (!table) return;
    const headings = Array.from(table.querySelectorAll("thead th"), th => th.textContent?.trim() || "Action");
    table.querySelectorAll("tbody tr").forEach(row => {
      Array.from(row.children).forEach((cell, index) => cell.setAttribute("data-label", headings[index] || "Details"));
    });
  });
  return <table ref={ref} {...props}>{children}</table>;
}
