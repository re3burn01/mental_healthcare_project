-- sql/layers.sql

-- Функция заполнения Enriched Layer из Features Layer и Cleaned Layer
CREATE OR REPLACE FUNCTION enriched_layer.populate_enriched_layer()
RETURNS INTEGER AS $$
DECLARE
    inserted_rows INTEGER;
BEGIN
    INSERT INTO enriched_layer.mental_health_enriched (
        record_id,
        distress_keyword_count,
        distress_density,
        split_group
    )
    SELECT 
        f.record_id,
        -- Подсчет ключевых маркеров дистресса в очищенном тексте
        (
            SELECT COUNT(*)
            FROM regexp_matches(
                c.cleaned_text,
                '\m(anxious|anxiety|depressed|depression|stress|panic|lonely|hopeless|tired|suicidal|pain|fear|sad|empty)\M',
                'gi'
            )
        ) AS distress_keyword_count,
        -- Плотность маркеров на 100 слов
        ROUND(
            (
                (SELECT COUNT(*) FROM regexp_matches(
                    c.cleaned_text,
                    '\m(anxious|anxiety|depressed|depression|stress|panic|lonely|hopeless|tired|suicidal|pain|fear|sad|empty)\M',
                    'gi'
                ))::NUMERIC / GREATEST(f.word_count, 1)
            ) * 100, 4
        ) AS distress_density,
        -- Детерминированное стратифицированное разбиение 70% train / 15% val / 15% test
        CASE 
            WHEN abs(hashtext(c.text_hash)) % 100 < 70 THEN 'train'
            WHEN abs(hashtext(c.text_hash)) % 100 < 85 THEN 'val'
            ELSE 'test'
        END AS split_group
    FROM features_layer.mental_health_features f
    JOIN cleaned_layer.mental_health_cleaned c ON f.record_id = c.record_id
    ON CONFLICT (record_id) DO NOTHING;

    GET DIAGNOSTICS inserted_rows = ROW_COUNT;
    RETURN inserted_rows;
END;
$$ LANGUAGE plpgsql;
