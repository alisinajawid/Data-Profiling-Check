"use client";

import DataTable from "@/components/DataTable";
import { useDataset } from "@/components/dataset/DatasetContext";
import ProfileTable from "@/components/ProfileTable";
import { Notice, PageBody, Section } from "@/components/ui/PageHeader";

export default function DataPage() {
  const { dataset, report } = useDataset();
  const checked = dataset.analyses[0]?.version_number;
  return (
    <PageBody wide>
      <div className="flex flex-col gap-10">
        {dataset.status === "active" ? (
          <DataTable
            datasetId={dataset.id}
            versions={dataset.versions}
            current={dataset.current_version}
            numericColumns={
              report?.profile.columns.filter((c) => c.inferred_type === "numeric").map((c) => c.name) ?? []
            }
          />
        ) : (
          <Notice tone="warn">The working copy is gone, so the rows cannot be shown. The reports are kept.</Notice>
        )}
        {report && (
          <Section
            title="About each column"
            description={`What each column holds and how many cells are empty${checked ? `, in version ${checked}` : ""}.`}
          >
            <ProfileTable profile={report.profile} />
          </Section>
        )}
      </div>
    </PageBody>
  );
}
