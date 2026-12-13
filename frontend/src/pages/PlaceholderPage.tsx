export function PlaceholderPage({ title, description }: { title: string; description: string }) {
  return (
    <div className="p-8 max-w-2xl">
      <h1 className="text-[20px] font-semibold text-ink">{title}</h1>
      <p className="text-sm text-ink-2 mt-2">{description}</p>
    </div>
  );
}
