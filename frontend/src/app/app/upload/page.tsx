import type { Metadata } from "next";

import UploadForm from "@/components/UploadForm";
import PageHeader, { PageBody } from "@/components/ui/PageHeader";

export const metadata: Metadata = { title: "Upload a file" };

export default function UploadPage() {
  return (
    <>
      <PageHeader
        title="Upload a file"
        description="CSV or Excel. A private working copy is kept for 24 hours; the reports stay in your history."
      />
      <PageBody>
        <UploadForm />
      </PageBody>
    </>
  );
}
