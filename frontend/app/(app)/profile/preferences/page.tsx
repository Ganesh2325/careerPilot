import type { Metadata } from "next";

import { CompaniesManager } from "@/components/profile/companies-manager";
import { SearchProfilesManager } from "@/components/profile/search-profiles-manager";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

export const metadata: Metadata = { title: "Career preferences" };

export default function PreferencesPage() {
  return (
    <div className="grid gap-6">
      <Card>
        <CardHeader>
          <CardTitle>Search profiles</CardTitle>
          <CardDescription>
            Target roles, locations, work modes, salary, and eligibility for each kind of job you want.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <SearchProfilesManager />
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Target and excluded companies</CardTitle>
          <CardDescription>
            Companies to look at first, and companies to keep out of your results.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <CompaniesManager />
        </CardContent>
      </Card>
    </div>
  );
}
