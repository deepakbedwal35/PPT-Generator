export default function PageHeader({ title, children }) {
  return (
    <div className="mb-8 max-w-2xl">
      <h1 className="text-3xl text-ink">{title}</h1>
      {children && <p className="mt-2 text-muted">{children}</p>}
    </div>
  );
}
