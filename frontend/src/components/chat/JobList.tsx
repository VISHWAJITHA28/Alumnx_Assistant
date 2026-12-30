import type { JobCard, SkillsProfile } from "@/lib/types";

export function ProfileCard({ profile }: { profile: SkillsProfile }) {
  const years = profile.years_experience;
  const facts = [
    ["Experience", years === null ? "" : years === 0 ? "Student or fresher" : `${years} ${years === 1 ? "year" : "years"}`],
    ["Suits", profile.roles.join(", ")],
    ["Qualifications", profile.qualifications.join(", ")],
    ["Skills", profile.skills.slice(0, 14).join(", ")],
  ].filter(([, value]) => value);
  return (
    <section className="mb-3 border-l-4 border-sun bg-[#fff8e3] px-3 py-2" aria-label="Your profile">
      <h3 className="font-semibold">{profile.headline || "Your profile"}</h3>
      <dl className="mt-1 space-y-0.5 text-sm">
        {facts.map(([label, value]) => (
          <div key={label}>
            <dt className="inline text-muted">{label}: </dt>
            <dd className="inline">{value}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

const PARTS = [["skills", "Skills"], ["experience", "Experience"], ["role", "Role"], ["location", "Location"]] as const;

export function JobList({ jobs }: { jobs: JobCard[] }) {
  return (
    <ol className="mt-3 divide-y divide-line border-y border-line">
      {jobs.map((job) => (
        <li key={job.url} className="py-3">
          <div className="flex items-start gap-3">
            <div className="min-w-0 flex-1">
              <h3 className="font-semibold">{job.title}</h3>
              <p className="text-sm text-muted">{[job.company, job.location].filter(Boolean).join(", ")}</p>
            </div>
            <a href={job.url} target="_blank" rel="noopener noreferrer" className="shrink-0 rounded-full bg-pine px-3 py-1.5 text-sm font-medium text-white hover:bg-pine-dark">
              View job
            </a>
          </div>
          {job.fit && <p className="mt-1.5 text-sm">{job.fit}</p>}
          {!!job.matched.length && <p className="mt-1 text-sm"><span className="text-muted">You have:</span> {job.matched.join(", ")}</p>}
          {!!job.gaps.length && (
            <p className="mt-0.5 text-sm"><span className="text-muted">To build:</span> {job.gaps.join(", ")}{job.advice && <span className="block">{job.advice}</span>}</p>
          )}
          <details className="mt-1.5 text-sm">
            <summary className="cursor-pointer text-muted hover:text-ink">{job.match}% match</summary>
            <dl className="mt-1 grid grid-cols-2 gap-x-4 text-muted sm:grid-cols-4">
              {PARTS.map(([key, label]) => <div key={key}><dt className="inline">{label} </dt><dd className="inline text-ink">{job.parts[key]}%</dd></div>)}
            </dl>
          </details>
        </li>
      ))}
    </ol>
  );
}
