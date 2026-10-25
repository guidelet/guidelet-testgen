import { ProblemWorkspace } from "../../components/PlatformUI";

export default async function ProblemPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <ProblemWorkspace problemId={id} />;
}
