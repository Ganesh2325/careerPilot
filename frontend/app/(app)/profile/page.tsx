import type { Metadata } from "next";

import { BasicDetailsForm } from "@/components/profile/basic-details-form";
import { ProfileVersions } from "@/components/profile/profile-versions";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

export const metadata: Metadata = { title: "Career Profile" };

export default function ProfilePage() {
  return (
    <div className="grid gap-6">
      <Card>
        <CardHeader>
          <CardTitle>Basic details</CardTitle>
          <CardDescription>How you appear on generated documents.</CardDescription>
        </CardHeader>
        <CardContent>
          <BasicDetailsForm />
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Profile versions</CardTitle>
          <CardDescription>Snapshots of your verified profile, newest first.</CardDescription>
        </CardHeader>
        <CardContent>
          <ProfileVersions />
        </CardContent>
      </Card>
    </div>
  );
}
