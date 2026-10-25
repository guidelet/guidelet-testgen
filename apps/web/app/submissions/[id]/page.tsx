import { SubmissionDetail } from "../../components/SubmissionDetail";

export default async function SubmissionPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <SubmissionDetail submissionId={id} />;
}
