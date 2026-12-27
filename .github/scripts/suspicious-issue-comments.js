"use strict";

// These heuristics flag potential risks, not proof that a comment is malicious.
function isSuspicious(body) {
  const text = body.replace(/`/g, "");
  const powershellExecution = /\b(?:iex|invoke-expression)\b/i;
  const powershellDownload = /\b(?:irm|iwr|invoke-restmethod|invoke-webrequest|downloadstring|downloadfile)\b/i;
  const shellDownloadAndExecute = /\b(?:curl|wget)\b[\s\S]{0,2000}?\|\s*(?:(?:sudo|env)\s+)*(?:ba|z|k)?sh\b/i;

  return (powershellExecution.test(text) && powershellDownload.test(text)) ||
    shellDownloadAndExecute.test(text);
}

async function flagSuspiciousComment({ github, context, core }) {
  const { comment, issue } = context.payload;
  if (!isSuspicious(comment.body || "")) return;

  const { owner, repo } = context.repo;
  const marker = `<!-- suspicious-issue-comment:${comment.id} -->`;
  const comments = await github.paginate(github.rest.issues.listComments, {
    owner,
    repo,
    issue_number: issue.number,
    per_page: 100,
  });
  if (comments.some(existing =>
    existing.user?.login === "github-actions[bot]" && existing.body?.includes(marker)
  )) return;

  await github.rest.issues.createComment({
    owner,
    repo,
    issue_number: issue.number,
    body: [
      `Warning: [This comment](${comment.html_url}) contains a command pattern that may be unsafe.`,
      "Do not run commands from it unless you understand and trust them. Maintainers should review it.",
      "This is an automated warning and may be a false positive.",
      marker,
    ].join("\n\n"),
  });
  core.warning(`Potentially unsafe issue comment: ${comment.html_url}`);
}

module.exports = { isSuspicious, flagSuspiciousComment };
