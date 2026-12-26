-- Keep admin-only predicates out of anonymous SELECT policies.
-- Preserve the existing authenticated access rules; do not grant anonymous access to the admin RPC.
alter policy "Published discussions are readable" on public.community_discussions to authenticated;
create policy discussions_anon_read_published on public.community_discussions for select to anon
using (status = 'published');

alter policy "Comments on visible discussions are readable" on public.community_comments to authenticated;
create policy comments_anon_read_published on public.community_comments for select to anon
using (status = 'published' and exists (
  select 1 from public.community_discussions d
  where d.id = community_comments.discussion_id and d.status = 'published'
));

alter policy polls_public_read on public.atelier_polls to authenticated;
create policy polls_anon_read_active on public.atelier_polls for select to anon using (active = true);

alter policy editorial_picks_public_read on public.editorial_picks to authenticated;
create policy editorial_picks_anon_read_active on public.editorial_picks for select to anon using (active = true);
