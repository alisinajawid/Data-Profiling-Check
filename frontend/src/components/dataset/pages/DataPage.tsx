"use client";

import DataTable from "@/components/DataTable";
import ExportButtons from "@/components/ExportButtons";
import { useDataset } from "@/components/dataset/DatasetContext";
import ProfileTable from "@/components/ProfileTable";
import { Notice, PageBody, Section } from "@/components/ui/PageHeader";

export default function DataPage() {
  const { dataset, report } = useDataset();
  return (
    <PageBody wide>
      <div className="flex flex-col gap-10">
        {report && (
          <Section title="Columns" description="What each column holds, as read from the data.">
            <ProfileTable profile={report.profile} />
          </Section>
        )}
        <Section title="Rows" description="Any version, so you can compare the original with the cleaned data.">
          {dataset.status === "active" ? (
            <div className="flex flex-col gap-3">
              <ExportButtons datasetId={dataset.id} version={dataset.current_version} />
              <DataTable datasetId={dataset.id} versions={dataset.versions} current={dataset.current_version} />
            </div>
          ) : (
            <Notice tone="warn">The working copy is gone, so the rows cannot be shown. The reports are kept.</Notice>
          )}
        </Section>
      </div>
    </PageBody>
  );
}
