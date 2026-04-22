# Manual Testing

## Fastest Local Flow

1. Run `./scripts/dev_status.sh`
2. Fill any missing Supabase values it reports
3. Run `./scripts/dev_up.sh`
4. Scan the QR code in Expo Go on the iPhone

If you only want to verify the backend locally without Supabase/mobile sign-in yet, run `./scripts/dev_up.sh --backend-only`.

## Local API Smoke Test

1. Run `./scripts/dev_up.sh --backend-only`
2. Confirm the printed health URL works from the terminal or another device on the same network
3. Use the sample curl snippets in the final README/answer

## Supabase + Mobile Flow

1. Apply the SQL migration in `supabase/migrations`
2. Create a test email/password user in Supabase Auth
3. Run `./scripts/dev_status.sh` and fill the missing values it reports
4. Run `./scripts/dev_up.sh`
5. Sign in from the app
6. Upload either `fixtures/images/camera_like.jpg` or a photo/video from the device library
7. Confirm the detail screen begins polling and layer cards populate over time

## Exact iPhone Testing Steps

1. Install Expo Go on the iPhone
2. Make sure the iPhone and the development machine are on the same network
3. Run `./scripts/dev_up.sh`
4. If the script reports missing Supabase values, stop and fill them in `apps/api/.env` and `apps/mobile/.env`
5. Re-run `./scripts/dev_up.sh`
6. Open the QR code from the Expo terminal in Expo Go
7. Sign in with a real Supabase test account
8. Tap `New Analysis`
9. Select a photo or video from the iPhone library
10. Wait for upload, session creation, and background analysis startup
11. On the detail screen, verify:
    - progress percentage changes
    - timeline items appear
    - layer results populate
    - evidence and contradiction sections render
    - a final verdict and trust score appear
