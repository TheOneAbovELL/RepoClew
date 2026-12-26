"use client";
import { Lifecycle } from "@/components/graph/lifecycle";
import { FlowList } from "@/components/graph/flows";
import { ImpactView } from "@/components/graph/impact";
import { SummaryDrill } from "@/components/app/summary-drill";
import { ButtonLink, ErrorState, SkeletonText } from "@/components/ui/basic";
import { useRepoData } from "@/lib/hooks";
import { repoHref } from "@/lib/links";
import { baseName } from "@/lib/tree";
import type { PathImpact } from "@/lib/types";
import type { Place, RightTab } from "@/lib/workspace";
import { Block } from "./shared";

/** The same tabs one or two steps further out: about a folder, or about the whole system. */
export function PlacePanel({ repo, place, tab }: { repo: string; place: Place; tab: RightTab }) {
  const folder = place.level === "folder", title = folder ? baseName(place.key) : "The whole system";
  const map = <ButtonLink size="sm" href={repoHref("architecture", repo, { view: "map", show: folder ? place.key : undefined })}>{folder ? "Show this folder on the map" : "Open the map"}</ButtonLink>;
  return (
    <div data-testid="place-panel" data-level={place.level} data-key={place.key}>
      {tab === "flow" ? <><Block title="How it starts"><Lifecycle repo={repo} /></Block><Block title="What the program does"><FlowList repo={repo} narrow /></Block></> : tab === "dependencies" ? (folder ? <FolderImpact repo={repo} path={place.key} /> : <Block title={title}><p className="mb-3 text-[0.8125rem] text-muted">Nothing lies outside the whole system. The architecture shows what its parts rely on.</p>{map}</Block>)
        : <><Block title={folder ? "This folder" : title}><SummaryDrill repo={repo} start={{ level: folder ? "module" : "repository", key: place.key }} /></Block><div className="px-5 pb-4">{map}</div></>}
    </div>
  );
}

function FolderImpact({ repo, path }: { repo: string; path: string }) {
  const q = useRepoData<PathImpact>(repo, "impact", { path });
  return <Block title={`If you change something in ${baseName(path)}`}>{q.isError ? <ErrorState error={q.error} onRetry={() => void q.refetch()} /> : !q.data ? <SkeletonText lines={6} /> : <ImpactView name={baseName(path)} impact={q.data} />}</Block>;
}
