import { exportCsv, exportExcel, exportFilename, type ExportColumn } from "./export";

export function ExportButtons<T>({
  filename,
  columns,
  rows,
}: {
  filename: string;
  columns: ExportColumn<T>[];
  rows: T[];
}) {
  if (!rows.length) return null;
  return (
    <div className="flex flex-wrap gap-2">
      <button
        type="button"
        className="rounded-md border border-slate-300 px-3 py-1.5 text-sm font-semibold text-slate-700 hover:bg-slate-50"
        onClick={() => exportCsv(exportFilename(filename, "csv"), columns, rows)}
      >
        Export CSV
      </button>
      <button
        type="button"
        className="rounded-md border border-slate-300 px-3 py-1.5 text-sm font-semibold text-slate-700 hover:bg-slate-50"
        onClick={() => exportExcel(exportFilename(filename, "xls"), columns, rows)}
      >
        Export Excel
      </button>
    </div>
  );
}
