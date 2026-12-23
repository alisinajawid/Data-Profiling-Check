"use client";

import AnomalyResults from "@/components/AnomalyResults";
import { useDataset } from "@/components/dataset/DatasetContext";
import { PageBody } from "@/components/ui/PageHeader";

export default function AnomaliesPage() {
  const { report } = useDataset();
  return (
    <PageBody>
      {report ? (
        report.anomalies.length ? (
          <AnomalyResults results={report.anomalies} />
        ) : (
          <p className="text-sm text-muted">No numeric columns were scanned for unusual values.</p>
        )
      ) : (
        <p className="text-sm text-muted">The checks have not run yet. Run them from the Overview.</p>
      )}
    </PageBody>
  );
}
