"use client";

import CleanPanel from "@/components/CleanPanel";
import { useDataset } from "@/components/dataset/DatasetContext";
import { Notice, PageBody } from "@/components/ui/PageHeader";
import { notifyDatasetsChanged } from "@/lib/events";

export default function CleanPage() {
  const { dataset, report, reload } = useDataset();
  if (dataset.status !== "active") {
    return (
      <PageBody>
        <Notice tone="warn">The working copy is gone, so this data cannot be cleaned. Upload the file again to continue.</Notice>
      </PageBody>
    );
  }
  return (
    <PageBody wide>
      <CleanPanel
        key={dataset.id}
        dataset={dataset}
        config={report?.config}
        issuesBefore={report?.summary.quality_issue_count}
        onChanged={() => {
          notifyDatasetsChanged();
          void reload();
        }}
      />
    </PageBody>
  );
}
