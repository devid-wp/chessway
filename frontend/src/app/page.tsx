import { redirect } from "next/navigation";

/** The dashboard is the application's home screen. */
export default function RootPage() {
  redirect("/dashboard");
}
