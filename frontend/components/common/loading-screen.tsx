import { Spinner } from "../ui/spinner";

export function LoadingScreen({ label = "Loading" }: { label?: string }) {
  return (
    <div className="flex min-h-[50dvh] flex-col items-center justify-center gap-3 text-muted-foreground">
      <Spinner size="lg" label={label} />
      <p aria-hidden="true" className="text-sm">
        {label}…
      </p>
    </div>
  );
}
