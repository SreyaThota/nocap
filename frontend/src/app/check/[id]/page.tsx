import type { Metadata } from "next";

import { CheckView } from "@/components/CheckView";

export const metadata: Metadata = { robots: { index: false, follow: false } };

export default async function CheckPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <CheckView id={id} />;
}
