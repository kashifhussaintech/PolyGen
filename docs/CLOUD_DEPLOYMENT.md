# PolyGen cloud deployment (free-first)

## GPU inference: Hugging Face ZeroGPU
1. Create a Hugging Face Space from the `gpu-space/` directory using the Gradio SDK.
2. Select ZeroGPU hardware in Space Settings. Free personal accounts currently have a limited daily quota (documented as 5 minutes/day); GPU availability and queue times are not guaranteed.
3. Wait until the Space is healthy, then set `POLYGEN_HF_SPACE_ID=your-user/your-space` in the backend environment.
4. If the Space is private, create a read token and set `HF_TOKEN` only as a backend secret. Never commit tokens. Add the deployed frontend origin to `POLYGEN_CORS_ORIGINS`.
5. The included worker uses OpenAI Shap-E text-conditioned generation, exports a GLB, and returns it through the Gradio API. Verify model dependency compatibility and run a real GPU smoke test after deployment; CPU-only CI cannot validate GPU inference.

## Cloud asset storage: Cloudflare R2
1. Create an R2 bucket named `polygen-assets` (or set `R2_BUCKET`).
2. Create an R2 API token scoped to that bucket with object read/write permissions.
3. Set `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, and `R2_SECRET_ACCESS_KEY` as backend secrets. Configure bucket CORS to allow `GET` from the deployed frontend origin so the browser-based GLB viewer can load private assets through short-lived signed URLs.
4. Install `boto3` (included in backend requirements). When credentials are absent, assets are stored locally. When configured, generated GLB files are uploaded to R2.

R2 documents 10 GB-month standard storage and request allowances in its free tier. Check current pricing and account eligibility before deployment.

## Frontend: Cloudflare Pages
Build from `frontend/` with `npm run build`, output directory `dist`. Configure the API base/proxy for your deployed backend; the local Vite proxy only applies during development.

## Security
- Keep Hugging Face and R2 tokens in environment secrets, never in Vite `VITE_*` variables.
- Use HTTPS for public deployments.
- Add authentication, per-user quotas, rate limits, request-size limits, and signed R2 downloads before opening the API publicly.
- Do not expose a public unrestricted ZeroGPU proxy.
