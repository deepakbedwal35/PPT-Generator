export default function PageHeader({ title, children }) {
  return (
    <div className="mb-8 max-w-3xl">
      <h1 className="text-2xl font-semibold tracking-tight text-ink sm:text-3xl">{title}</h1>
      {children && <p className="mt-2 text-base text-muted">{children}</p>}
    </div>
  );
}
