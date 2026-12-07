const SHARING: Record<string, string> = {
  private: "Private",
  org: "Organization",
  public: "Everyone",
  shared: "Groups",
};

export function sharingLabel(access?: string | null) {
  if (!access) return "—";
  return SHARING[access.toLowerCase()] || access;
}

export function GroupTitles({ groups }: { groups?: string[] }) {
  if (!groups?.length) return <>—</>;
  return (
    <span>
      {groups.map((title, index) => (
        <span key={`${title}-${index}`} className="block">{title}</span>
      ))}
    </span>
  );
}
