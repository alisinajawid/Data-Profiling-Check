import BackendStatus from "@/components/BackendStatus";
import UploadForm from "@/components/UploadForm";

export default function Home() {
  return (
    <main className="mx-auto flex w-full max-w-3xl flex-1 flex-col gap-6 px-6 py-16">
      <header className="flex flex-col gap-2">
        <p className="text-sm font-medium uppercase tracking-wide text-zinc-500">
          Senior Thesis Prototype
        </p>
        <h1 className="text-3xl font-semibold text-zinc-900 dark:text-zinc-50">
          Data Quality Assessment
        </h1>
        <p className="text-zinc-600 dark:text-zinc-400">
          Upload a CSV or Excel file to see its profile, data-quality findings,
          and possible numeric anomalies.
        </p>
      </header>

      <BackendStatus />

      <UploadForm />
    </main>
  );
}
