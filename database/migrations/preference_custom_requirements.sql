-- Optional free-text requirements for the cold-start shopping questionnaire.
-- Safe to run for both techshopping and techshopping_test.

alter table user_preferences
    add column if not exists custom_requirements varchar(500);

alter table user_preferences
    drop constraint if exists chk_user_preferences_one_answer;

alter table user_preferences
    add constraint chk_user_preferences_one_answer
        check (num_nonnulls(category_id, brand_id, need_id, price_level, custom_requirements) = 1);
