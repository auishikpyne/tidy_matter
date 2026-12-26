-- Create the subscription_tier enum
CREATE TYPE public.subscription_tier AS ENUM ('free', 'pro', 'law_firm');

-- Add the tier column to the existing profiles table
-- Assuming the profiles table exists from the initial_schema.sql
ALTER TABLE public.profiles 
ADD COLUMN IF NOT EXISTS tier public.subscription_tier DEFAULT 'free'::public.subscription_tier;

-- Comment on the column for documentation
COMMENT ON COLUMN public.profiles.tier IS 'The subscription tier of the user, used for Role-Based Access Control (RBAC).';
