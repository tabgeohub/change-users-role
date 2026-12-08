import { useEffect, useState, type ReactNode } from "react";

export const PAGE_SIZE = 20;

export function usePaged<T>(items: T[], resetKey: string, pageSize = PAGE_SIZE) {
  const [page, setPage] = useState(0);
  const pages = Math.max(1, Math.ceil(items.length / pageSize));

  useEffect(() => {
    setPage(0);
  }, [resetKey, pageSize]);

  const current = Math.min(page, pages - 1);

  function go(next: number) {
    setPage(Math.min(Math.max(0, next), pages - 1));
  }

  return {
    page: current,
    pages,
    slice: items.slice(current * pageSize, current * pageSize + pageSize),
    setPage: go,
  };
}

export function PageControls({ page, pages, onPage }: { page: number; pages: number; onPage: (page: number) => void }) {
  if (pages <= 1) return null;
  const button = "rounded-md border border-slate-300 px-3 py-1.5 font-semibold text-slate-700 disabled:opacity-40";
  return (
    <div className="mt-3 flex flex-wrap items-center gap-3 text-sm">
      <button type="button" disabled={page <= 0} onClick={() => onPage(page - 1)} className={button}>Previous</button>
      <span className="text-slate-500">Page {page + 1} of {pages}</span>
      <button type="button" disabled={page >= pages - 1} onClick={() => onPage(page + 1)} className={button}>Next</button>
    </div>
  );
}

export function Paged<T>({ items, resetKey, pageSize = PAGE_SIZE, children }: { items: T[]; resetKey: string; pageSize?: number; children: (rows: T[]) => ReactNode }) {
  const paging = usePaged(items, resetKey, pageSize);
  return (
    <>
      {children(paging.slice)}
      <PageControls page={paging.page} pages={paging.pages} onPage={paging.setPage} />
    </>
  );
}
