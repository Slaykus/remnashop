msg-main-menu =
    <b>[👤](emoji:5431484142955042536) Профиль</b>:
    <blockquote>
    • <b>ID</b>: <code>{ $user_id }</code>
    • <b>Имя</b>: { $user_name }
    • <b>Статус</b>: { $status_tier ->
        [1] [☁️](emoji:5431362105754296012) Облако
        [2] [🌩️](emoji:5431433165988209445) Туча
        [3] [🌧️](emoji:5433946872907606413) Дождь
        [4] [⛈️](emoji:5431693264912690049) Шторм
       *[0] —
    }
    • <b>Персональная скидка</b>: { $user_discount }%
    </blockquote>

    { $subscription_block }
msg-how-connect =
    <b>[🧭](emoji:5433622474027740592) Как подключиться</b>

    <blockquote>
    1. Нажмите «Подключиться» в меню и скопируйте ссылку подписки.
    2. Установите приложение: Happ, V2RayTun, Streisand или FoXray.
    3. Вставьте ссылку подписки в приложение (Import from clipboard / URL).
    4. Включите соединение и выберите ноду.
    </blockquote>

    <i>Если что-то не получается — напишите в поддержку, поможем.</i>
frg-menu-subscription =
    { $is_trial ->
        [1] <b>[🎁](emoji:5431744001361352063) Пробная подписка</b>:
       *[0] <b>[💳](emoji:5431887891355703774) Подписка</b>:
    }
    { $status ->
        [ACTIVE]
            <blockquote>
            • <b>Лимит трафика</b>: { $traffic_limit }
            • <b>Лимит устройств</b>: { $device_limit }
            • <b>Действует до</b>: { $expire_at }
            </blockquote>
        [EXPIRED]
            <blockquote>
            • Срок действия истёк.
            { $grace }

            <i>{ $is_trial ->
                [0] Ваша подписка истекла. Продлите её, чтобы продолжить пользоваться сервисом!
               *[1] Ваш бесплатный пробный период закончился. Оформите подписку, чтобы продолжить пользоваться сервисом!
            }</i>
            </blockquote>
        [LIMITED]
            <blockquote>
            • Ваш трафик израсходован.

            <i>{ $is_trial ->
                [0] { $traffic_strategy ->
                    [NO_RESET] Продлите подписку, чтобы сбросить трафик и продолжить пользоваться сервисом!
                   *[RESET] Трафик восстановится в начале следующего периода. Вы также можете продлить подписку, чтобы сбросить трафик.
                }
               *[1] { $traffic_strategy ->
                    [NO_RESET] Оформите подписку, чтобы продолжить пользоваться сервисом!
                   *[RESET] Трафик восстановится в начале следующего периода. Вы также можете оформить подписку, чтобы пользоваться сервисом без ограничений.
                }
            }</i>
            </blockquote>
       *[DISABLED]
            <blockquote>
            • Ваша подписка отключена.

            <i>Свяжитесь с поддержкой для выяснения причины!</i>
            </blockquote>
    }

    Ещё подписок: { $extra_count } — смотрите «Мои подписки».
frg-menu-no-subscription =
    <blockquote>
    У вас нет оформленной подписки.

    <i>{ $trial_available ->
        [1] [🎁](emoji:5431744001361352063) Для вас доступен бесплатный пробник — нажмите кнопку ниже, чтобы его получить.
       *[0] { $trial_paid ->
            [1] 🚀 Попробуйте сервис за { $trial_price } — нажмите кнопку ниже.
           *[0] ↘️ Чтобы купить доступ, нажмите «Купить подписку».
        }
    }</i>
    </blockquote>
frg-subscription-status = { $status ->
        [ACTIVE] Активна
        [LIMITED] Исчерпан трафик
        [EXPIRED] Истекла
        [DISABLED] Отключена
        [DELETED] Удалена
       *[other] { $status }
    }
frg-subscription-unlimited = Безлимит
frg-subscription-grace = • Льготный период{ $grace_until ->
        [none] {""}
       *[other] {" "}до { $grace_until }
    }
frg-subscription-card-grace = • <b>Льготный период</b>{ $grace_until ->
        [none] {""}
       *[other] {" "}до { $grace_until }
    }
frg-subscription-card-hold = • <b>Отключена до</b>: { $until }
    { $reason ->
        [TORRENT] Мы заметили торрент-трафик — он запрещён правилами сервиса.
        [SHARING] Мы заметили, что подписка используется на слишком большом числе устройств в обход ограничения.
        [ABUSE] Мы заметили нарушение правил сервиса.
        [PAYMENT_REVIEW] Мы проверяем ваш платёж.
       *[other] { $reason }
    }
    <i>{ $comment }</i>
frg-subscription-traffic-limit = { $traffic_limit } ГБ
msg-window-gone = Этот экран больше недоступен.
msg-start-welcome = Добро пожаловать!
msg-paysupport = 💸 <b>Чтобы запросить возврат, обратитесь в службу поддержки.</b>
msg-menu-devices =
    <b>[📱](emoji:5433608163196706522) Управление устройствами</b>

    Подключено: { $devices_max ->
        [0] { $devices_current }
       *[other] { $devices_current } / { $devices_max }
    }
msg-menu-device =
    <b>{ $device_name }</b>
    Модель: { $device_model }
    Система: { $device_system }
    Приложение: { $device_app }
    Подключено: { $device_created_at_local }
msg-menu-device-rename = Отправьте новое имя для «{ $device_name }» — до { $device_name_max_length } символов.
msg-menu-devices-confirm-delete = [🗑](emoji:5433693255088776864) <b>Подтвердите удаление устройства</b>
msg-menu-devices-confirm-delete-all =
    {"["}🗑](emoji:5433693255088776864) <b>Подтвердите удаление всех устройств</b>

    Ссылка подключения сменится, все устройства потеряют доступ — каждое придётся подключать заново по новой ссылке.
msg-menu-devices-confirm-delete-all-keep-link =
    {"["}🗑](emoji:5433693255088776864) <b>Подтвердите удаление всех устройств</b>

    Устройства отключатся, а ссылка подключения останется прежней. Чтобы подключиться снова, обновите подписку в приложении.
msg-menu-devices-confirm-reissue =
    {"["}🔄](emoji:5431450139698962745) <b>Перевыпуск подписки</b>

    {"["}⚠️](emoji:5431713747611722012) После сброса старая ссылка <b>перестанет работать</b> и все устройства придется заново переподключать.

    Вам потребуется:
    • Удалить старую подписку из приложения
    • Добавить новую ссылку из раздела «Подключиться»

    Вы уверены, что хотите сбросить ссылку?

btn-menu =
    .connect = Подключиться
    .connect-icon = ⚡
    .connect-icon-id = 5431350621011746205
    .connect-choice = Подключиться
    .connect-choice-icon = ⚡
    .connect-choice-icon-id = 5431350621011746205
    .connect-not-available = { $subscription_problem ->
        [LIMITED] ПРЕВЫШЕН ЛИМИТ ТРАФИКА
        [EXPIRED] СРОК ДЕЙСТВИЯ ИСТЁК
       *[other] ВАША ПОДПИСКА НЕ РАБОТАЕТ
    }
    .connect-not-available-icon = ⚠️
    .connect-not-available-icon-id = 5431713747611722012
    .trial = ПОПРОБОВАТЬ БЕСПЛАТНО
    .trial-icon = 🌧️
    .trial-icon-id = 5434043784549673084
    .trial-paid = ПОПРОБОВАТЬ ЗА { $trial_price }
    .trial-paid-icon = 🌧️
    .trial-paid-icon-id = 5434043784549673084
    .devices = Мои устройства
    .devices-icon = 📱
    .devices-icon-id = 5433608163196706522
    .support = Поддержка
    .support-icon = 💬
    .support-icon-id = 5431834255804113657
    .web-cabinet = Личный кабинет
    .web-cabinet-icon = 🌐
    .web-cabinet-icon-id = 5431837348180565162
    .subscription = Подписка
    .subscription-icon = 💎
    .subscription-icon-id = 5431887891355703774
    .subscriptions = Мои подписки
    .subscriptions-icon = 💎
    .subscriptions-icon-id = 5431887891355703774
    .purchase = Купить подписку
    .purchase-icon = 💰
    .purchase-icon-id = 5433718990532814817
    .promocode = Промокод
    .promocode-icon = 🎟
    .promocode-icon-id = 5431503878329774916
    .referrals = Пригласить друга
    .referrals-icon = 👥
    .referrals-icon-id = 5434067728992347183
    .legal = Документы
    .legal-icon = 📄
    .how-connect = Как подключиться?
    .how-connect-icon = 🧭
    .how-connect-icon-id = 5433622474027740592
    .saved-methods = Сохранённые способы оплаты
    .saved-methods-icon = 💳

btn-legal =
    .OFFER = Публичная оферта
    .USER_AGREEMENT = Пользовательское соглашение
    .PRIVACY_POLICY = Политика конфиденциальности
    .PERSONAL_DATA_CONSENT = Согласие на обработку данных
    .RECURRING_TERMS = Условия автоплатежей

msg-legal-list = Правовые документы. Выберите, какой прочитать.
msg-legal-gate =
    <b>Перед началом работы</b>
    Чтобы пользоваться ботом, ознакомьтесь с документами ниже и примите их.
msg-legal-gate-update =
    <b>Мы обновили документы</b>
    Посмотрите новую редакцию и примите её, чтобы продолжить.

msg-legal-gate-consent =
    <b>Согласие на обработку персональных данных</b>
    Чтобы продолжить, прочитайте согласие и подтвердите его.

btn-legal-gate =
    .accept = ✅ Принимаю
    .consent = ✅ Даю согласие

btn-devices =
    .item = { $platform_icon } { $device_name } — { $created_at }
    .rename = Переименовать
    .rename-icon = ✏️
    .delete = Удалить
    .delete-icon = 🗑
    .delete-icon-id = 5433693255088776864
    .clear-name = Сбросить имя
    .clear-name-icon = ↩️
    .delete-all = Удалить все устройства
    .delete-all-icon = 🗑
    .delete-all-icon-id = 5433693255088776864
    .reissue = Перевыпустить подписку
    .reissue-icon = 🔄
    .reissue-icon-id = 5431450139698962745
    .confirm-delete = Да, удалить
    .confirm-delete-icon = ✅
    .confirm-delete-icon-id = 5433838236004820271
    .confirm-reissue = Да, сбросить
    .confirm-reissue-icon = ✅
    .confirm-reissue-icon-id = 5433838236004820271
    .cancel-reissue = Нет
    .cancel-reissue-icon = ❌
    .cancel-reissue-icon-id = 5433773811495378237

msg-subscriptions-list =
    <b>💳 Мои подписки</b>

    <blockquote>
    Выберите подписку, чтобы подключиться, продлить её или сменить план.
    </blockquote>
msg-subscriptions-connect =
    <b>🚀 Подключение</b>

    <blockquote>
    Выберите подписку, которую хотите подключить.
    </blockquote>
msg-subscription-card =
    { $is_trial ->
        [1] <b>[🎁](emoji:5431744001361352063) Пробная подписка</b>
       *[0] <b>{ $has_plan_icon ->
            [1] { $plan_icon }
           *[0] [💳](emoji:5431887891355703774)
        } Подписка: { $plan_label }</b>
    }
    <blockquote>
    • <b>Статус</b>: { $status ->
        [ACTIVE] 🟢 Активна
        [LIMITED] 🟡 Исчерпан трафик
        [EXPIRED] 🔴 Истекла
        [DISABLED] ⚫ Отключена
        [DELETED] Удалена
       *[other] { $status }
    }
    • <b>Лимит трафика</b>: { $traffic_limit ->
        [0] Безлимит
       *[other] { $traffic_limit } ГБ
    }
    • <b>Лимит устройств</b>: { $device_limit ->
        [0] Безлимит
       *[other] { $device_limit }
    }
    • <b>Действует до</b>: { $expire_at }
    { $grace }
    { $hold }
    </blockquote>

    { $auto_renew }
msg-referrals =
    <b>[👥](emoji:5434067728992347183) Пригласить друзей</b>

    { $referral_link_note }
    <blockquote>
    • <b>Telegram</b>: <code>{ $referral_url }</code>
    • <b>Браузер</b>: <code>{ $cabinet_referral_url }</code>
    </blockquote>

    <b>[📊](emoji:5431409921625205825) Статистика</b>:
    <blockquote>
    • <b>Приглашено вами</b>: { $referrals_level_1 }
    • <b>Приглашено вашими друзьями</b>: { $referrals_level_2 }
    • <b>Баллы</b>: { $points }
    • <b>Бонусные дни</b>: { $bonus_days }
    </blockquote>

frg-referral-link = Делитесь вашей уникальной ссылкой и получайте награды!
frg-referral-one-time-link = Делитесь вашей уникальной ссылкой и получайте награды! Ссылка одноразовая: приведёт одного друга и действует до { $expires_at }.

btn-subscriptions =
    .purchase = Купить подписку
    .purchase-icon = 💰
    .purchase-icon-id = 5433718990532814817
    .item = { $status ->
        [ACTIVE] 🟢 { $plan_name } · до { $expire_at }
        [UNLIMITED] 🟢 { $plan_name } · бессрочно
        [LIMITED] 🟡 { $plan_name } · трафик исчерпан
        [EXPIRED] 🔴 { $plan_name } · истекла { $expire_at }
        [DISABLED] ⚫ { $plan_name } · отключена
       *[other] { $plan_name } · { $expire_at }
    }

btn-subscription =
    .renew = Продлить
    .renew-icon = 🔁
    .renew-icon-id = 5433858061573858779
    .change = Изменить
    .change-icon = 🔀
    .change-icon-id = 5433956609598464803

msg-referrals-about =
    <b>❓ Как это работает?</b>

    <b>1️⃣ Поделитесь ссылкой</b>
    <blockquote>
    Отправьте её другу или покажите QR-код.
    </blockquote>

    <b>2️⃣ Друг регистрируется по ссылке</b>
    <blockquote>
    { $invitee_reward_amount ->
        [0] И закрепляется за вами.
       *[other] { $invitee_reward_trigger ->
            [FIRST_PURCHASE] И после первой покупки получает
           *[REGISTRATION] И сразу получает
        } +{ $invitee_reward_amount } { $invitee_reward_type ->
            [POINTS] { $invitee_reward_amount ->
                [one] балл
                [few] балла
               *[other] баллов
            }
           *[EXTRA_DAYS] { $invitee_reward_amount ->
                [one] бонусный день
                [few] бонусных дня
               *[other] бонусных дней
            }
        }.
    }
    </blockquote>

    <b>3️⃣ Друг оплачивает подписку</b>
    <blockquote>
    Вы получаете { $reward_terms }. { $accrual_strategy ->
        [EVERY_PAYMENT] За каждую его оплату: покупку, продление и смену тарифа.
       *[FIRST_PAYMENT] Только за его первую оплату.
    }
    { $reward_levels }
    </blockquote>

    { $reward_type ->
        [POINTS] <b>4️⃣ Обменивайте баллы</b>
        <blockquote>
        Нажмите «Вывести баллы» и напишите в поддержку — администратор проведёт обмен.
        </blockquote>
       *[EXTRA_DAYS] <b>4️⃣ Применяйте бонусные дни</b>
        <blockquote>
        Добавьте их к любой своей подписке.
        </blockquote>
    }

    <i>Пригласить можно только того, кто ещё не пользуется сервисом. Пробные подписки и подписки по промокоду наград не приносят. Если платёж вернут, награда за него аннулируется.</i>
frg-referral-terms = { $reward_strategy ->
        [PERCENT] { $reward_type ->
            [POINTS] { $amount }% от оплаты друга баллами
           *[EXTRA_DAYS] { $amount }% от купленных другом дней — бонусными днями
        }
       *[AMOUNT] { $reward_type ->
            [POINTS] +{ $amount } { $amount ->
                [one] балл
                [few] балла
               *[other] баллов
            } за оплату друга
           *[EXTRA_DAYS] +{ $amount } { $amount ->
                [one] день
                [few] дня
               *[other] дней
            } за оплату друга
        }
    }
frg-referral-levels = Друзья ваших друзей тоже приносят награду:
frg-referral-level = { $level } уровень — { $terms }
msg-referrals-redeem-amount =
    Бонусных дней: { $bonus_days }.

    Отправьте, сколько дней добавить к подписке (не больше { $max_days }), или обменяйте все.
msg-referrals-confirm-reset-code = Создать новую реферальную ссылку? Старая перестанет работать.
msg-referrals-redeem-target = Выберите подписку, к которой добавить { $bonus_days } { $bonus_days ->
        [one] бонусный день
        [few] бонусных дня
       *[other] бонусных дней
    }:

btn-referrals =
    .about = Подробнее о награде
    .about-icon = ❓
    .about-icon-id = 5431426830911448115
    .copy = Ссылка для Telegram
    .copy-icon = 📋
    .copy-icon-id = 5433724552515460070
    .copy-cabinet = Ссылка для браузера
    .copy-cabinet-icon = 🌐
    .copy-cabinet-icon-id = 5431837348180565162
    .share = Пригласить
    .share-icon = 📩
    .share-icon-id = 5433790699306787710
    .withdraw = Обменять баллы
    .withdraw-icon = ⭐
    .withdraw-icon-id = 5431658449907789518
    .redeem = Обменять бонусные дни
    .redeem-icon = 🎁
    .redeem-icon-id = 5431744001361352063
    .redeem-all = Все ({ $days })
    .redeem-all-icon = 🎁
    .redeem-all-icon-id = 5431744001361352063
    .qr = QR-код
    .qr-icon = 🔳
    .qr-icon-id = 5431763569232355197
    .reset-code = Сбросить реф. ссылку
    .reset-code-icon = 🔄
    .reset-code-icon-id = 5431450139698962745
    .confirm-reset-code = Да, создать
    .confirm-reset-code-icon = ✅
    .confirm-reset-code-icon-id = 5433838236004820271
    .cancel-reset-code = Отмена
    .cancel-reset-code-icon = ❌
    .cancel-reset-code-icon-id = 5433773811495378237
    .add-link = Новая реферальная ссылка
    .add-link-icon = 🔄

btn-back =
    .general = Назад
    .general-icon = ⬅️
    .general-icon-id = 5434137616700186409

ntf-subscription =
    .gone = ❌ Эта подписка больше недоступна.

ntf-devices =
    .deleted = ✅ Устройство удалено.
    .all-deleted = ✅ Все устройства удалены.
    .reissued = ✅ Подписка успешно перевыпущена.
    .failed = ❌ Что-то пошло не так. Попробуйте позже.
    .delete-cooldown = ⏳ Удалить устройство можно будет через { $wait }.
    .delete-all-cooldown = ⏳ Удалить все устройства можно будет через { $wait }.
    .reissue-cooldown = ⏳ Перевыпустить ссылку подключения можно будет через { $wait }.
    .renamed = ✅ Имя устройства сохранено.
    .name-cleared = ✅ Имя устройства сброшено.
    .name-too-long = ⚠️ Имя должно быть не длиннее { $max } символов.
    .gone = ❌ Это устройство уже отключено.

ntf-access =
    .restricted = 🚧 Бот находится на обслуживании. Попробуйте позже.
    .registration-disabled = ❌ Регистрация новых пользователей отключена.
    .invite-only = ❌ Регистрация доступна только по приглашению.
    .payments-disabled = 🚧 Платежи временно недоступны! Вы получите уведомление после восстановления.

ntf-common =
    .unknown-error = ❌ Что-то пошло не так. Попробуйте ещё раз.
    .trial-unavailable = ⚠️ Пробная подписка временно недоступна.
    .trial-activated = ✅ Пробная подписка активирована.
    .connect-not-available = ⚠️ { $status ->
        [LIMITED] Вы израсходовали весь доступный объём трафика. { $is_trial ->
            [1] { $reset_in ->
                [none] Оформите подписку, чтобы продолжить пользоваться сервисом!
               *[other] Трафик будет восстановлен через { $reset_in }. Вы также можете оформить подписку, чтобы пользоваться сервисом без ограничений.
            }
           *[0] { $reset_in ->
                [none] Продлите подписку, чтобы сбросить трафик и продолжить пользоваться сервисом!
               *[other] Трафик будет восстановлен через { $reset_in }. Вы также можете продлить подписку, чтобы сбросить трафик.
            }
        }
        [EXPIRED] { $is_trial ->
            [1] Бесплатный пробный период завершён. Оформите подписку, чтобы продолжить пользоваться сервисом.
           *[0] Срок действия вашей подписки истёк. Продлите подписку или оформите новую.
        }
       *[other] Произошла ошибка при проверке статуса или подписка была отключена. Обратитесь в поддержку.
    }
    .access-restricted = ❌ Доступ ограничен.

ntf-purchase =
    .stars-rejected = Этот заказ уже нельзя оплатить. Начните покупку заново.
    .plan-unavailable = ❌ Этот тариф больше недоступен — выберите другой.
    .renew-unavailable = ❌ Текущий план устарел и недоступен для продления.
    .limit-reached = ❌ Достигнут лимит подписок.
    .method-unavailable = ❌ Этот способ оплаты сейчас недоступен.
    .discount-used = ⚠️ Скидка уже использована — проверьте новую цену.
    .price-changed = ⚠️ Цена изменилась — выберите срок ещё раз, чтобы увидеть новую сумму.
    .failed = ❌ Ошибка при создании платежа. Попробуйте позже.
    .no-plans = ❌ В данный момент нет доступных планов.
    .no-methods = ❌ В данный момент нет доступных платежных систем.
    .invalid-email = ❌ Это не похоже на адрес почты. Проверьте и отправьте ещё раз.
    .charge-sent = ⏳ Платёж обрабатывается. Результат придёт отдельным сообщением.
    .card-declined = ❌ Банк отклонил оплату. Выберите другой способ оплаты.
    .charge-in-progress = ⏳ Предыдущая оплата ещё обрабатывается. Платить повторно не нужно.

msg-purchase-plan = <b>[📦](emoji:5431887363074728345) Выберите план</b>
msg-purchase-duration =
    <b>⏳ Выберите длительность</b>

    { $plan_details }

    { $discount_notice }

    { $plan_changed_notice }
msg-purchase-email =
    <b>📧 Укажите email</b>

    Отправьте адрес почты сообщением — на него придёт чек об оплате.
msg-purchase-method =
    <b>[💳](emoji:5433625699548179370) Выберите способ оплаты</b>

    { $plan_details }

    { $discount_notice }
frg-purchase-plan =
    <b>{ $plan_name }</b>:
    <blockquote>
    { $description }
    • <b>Лимит трафика</b>: { $traffic_limit ->
        [0] Безлимит
       *[other] { $traffic_limit } ГБ
    }
    • <b>Лимит устройств</b>: { $device_limit ->
        [0] Безлимит
       *[other] { $device_limit }
    }
    • <b>Длительность</b>: { $period }
    </blockquote>
frg-purchase-discount = <i>Цены указаны с учётом вашей скидки { $percent }%</i>
frg-purchase-plan-changed = <i>ℹ️ Условия тарифа изменились с момента покупки. После продления подписка перейдёт на новые условия — они указаны выше.</i>
frg-purchase-type-notice = { $purchase_type ->
        [RENEW] <i>[⚠️](emoji:5431713747611722012) Текущая подписка будет <u>продлена</u> на выбранный срок.</i>
       *[other] <i>[⚠️](emoji:5431713747611722012) Текущая подписка будет <u>заменена</u> выбранным тарифом. Неиспользованная часть оплаты добавится к новому сроку.</i>
    }
msg-purchase-confirm =
    <b>[🛒](emoji:5433718990532814817) { $purchase_type ->
        [RENEW] Подтверждение продления
        [CHANGE] Подтверждение смены тарифа
       *[other] Подтверждение покупки
    }</b>

    <blockquote>
    • <b>Тариф</b>: { $plan_name } · { $period }
    • <b>Лимит трафика</b>: { $traffic_limit ->
        [0] Безлимит
       *[other] { $traffic_limit } ГБ
    }
    • <b>Лимит устройств</b>: { $device_limit ->
        [0] Безлимит
       *[other] { $device_limit }
    }
    • <b>Способ оплаты</b>: { $method }
    </blockquote>

    <blockquote>
    • <b>Цена тарифа</b>: { $base_price }
    • <b>Зачёт оплаты прежнего тарифа</b>: −{ $credit }
    • <b>Акция тарифа</b>: { $promo_percent }%
    • <b>Ваша скидка</b>: { $discount_percent }%
    • <b>Минимальный платёж</b>: { $min_amount }
    • <b>Итого</b>: { $is_free ->
        [1] Бесплатно
       *[0] { $has_saving ->
            [1] <s>{ $total_before }</s> <b>{ $total }</b>
           *[0] <b>{ $total }</b>
        }
    }
    <i>Вы экономите { $savings }</i>
    </blockquote>

    { $plan_changed_notice }

    { $recurring_notice }

    { $type_notice }

    { $terms_notice }
frg-purchase-change-unlimited-notice = { $kind ->
        [credit] <i>⚠️ Текущая подписка будет <u>заменена</u> выбранным тарифом. Оплаченное за текущую бессрочную подписку уже вычтено из цены.</i>
       *[other] <i>⚠️ Текущая подписка будет <u>заменена</u> выбранным тарифом. Неиспользованная часть оплаты <u>не переносится</u>.</i>
    }
frg-purchase-change-credit-days-notice = <i>⚠️ Текущая подписка будет <u>заменена</u> выбранным тарифом. За неиспользованную часть оплаты к новому сроку добавится <b>{ $days }</b>.</i>
frg-purchase-terms-notice = <i>Оплачивая, вы принимаете { $documents ->
        [offer] <a href="https://t.me/{ $bot_username }?start={ $offer_payload }">Публичную оферту</a>
        [recurring] <a href="https://t.me/{ $bot_username }?start={ $recurring_payload }">условия автоплатежей</a>
       *[both] <a href="https://t.me/{ $bot_username }?start={ $offer_payload }">Публичную оферту</a> и <a href="https://t.me/{ $bot_username }?start={ $recurring_payload }">условия автоплатежей</a>
    }</i>
frg-subscription-recurring = <b>Автопродление включено</b>
frg-subscription-recurring-off = <b>Автопродление отключено</b>
frg-subscription-recurring-paused = <b>Автопродление приостановлено</b>
btn-recurring =
    .consent-off = Включить автопродление
    .consent-off-icon = ⬜
    .consent-on = Автопродление включено
    .consent-on-icon = ✅
    .terms = Условия автоплатежей
    .terms-icon = 📄
    .enable = Автопродление: выключено
    .enable-icon = ⬜
    .disable = Автопродление: включено
    .disable-icon = ✅
    .keep = Оставить автопродление
    .keep-icon = ✅
    .disable-anyway = Всё равно выключить
    .disable-anyway-icon = ❌
ntf-recurring =
    .consent-required = Для оплаты через ЮKassa подтвердите согласие на автопродление или выберите другой способ оплаты.
    .terms-changed = Условия оплаты или автопродления изменились. Выберите срок и подтвердите согласие заново.
    .payment-in-progress = Автоматическое продление этой подписки уже оплачивается. Дождитесь результата — повторно платить не нужно.
    .enabled = Автопродление включено.
    .disabled = Автопродление отключено. Новых списаний не будет; уже отправленный платёж может завершиться.
    .unavailable = Автопродление недоступно. Оплатите подписку через ЮKassa или обратитесь в поддержку.
msg-purchase-pay = Заказ создан. Нажмите кнопку ниже, чтобы оплатить.
msg-purchase-link-choice = У вас уже есть подписка { $plan_name }. Продлить её или купить ещё одну?
msg-purchase-new-choice = У вас уже есть оплаченная подписка. Вы уверены, что хотите купить ещё одну, а не продлить действующую?
msg-purchase-renew-choice = У вас уже есть оплаченная подписка { $plan_name }. Продлить её или купить ещё одну?

btn-purchase =
    .duration = { $period } | { $is_free ->
        [1] 🎁
       *[0] { $price } { $currency_symbol }
    }
    .back-plans = Назад к выбору плана
    .back-plans-icon = ⬅️
    .back-plans-icon-id = 5434137616700186409
    .back-duration = Изменить длительность
    .back-duration-icon = ⬅️
    .back-duration-icon-id = 5434137616700186409
    .back-method = Изменить способ оплаты
    .back-method-icon = ⬅️
    .back-method-icon-id = 5434137616700186409
    .method = { $gateway } | { $price } { $currency_symbol }{ $min_amount ->
        [1] {" "}(минимальный платёж)
       *[other] { $markup ->
            [0] {""}
           *[other] {" "}(+{ $markup }%)
        }
    }
    .pay = Оплатить { $amount }
    .pay-icon = 💳
    .pay-icon-id = 5433625699548179370
    .get-free = Получить бесплатно
    .get-free-icon = 🎁
    .go-to-payment = Перейти к оплате
    .go-to-payment-icon = 💳
    .go-to-payment-icon-id = 5433625699548179370
    .menu = Главное меню
    .menu-icon = 🏠
    .menu-icon-id = 5433682723828966023
    .link-renew = Продлить: { $subscription }
    .link-renew-icon = 🔁
    .link-renew-icon-id = 5433858061573858779
    .link-new = Купить новую
    .link-new-icon = 💰
    .link-new-icon-id = 5433718990532814817
    .confirm-new = Да, купить новую
    .confirm-new-icon = ✅
    .confirm-new-icon-id = 5433838236004820271
    .cancel-new = Отмена
    .cancel-new-icon = ❌
    .cancel-new-icon-id = 5433773811495378237
    .renew-instead = Продлить
    .renew-instead-icon = 🔁
    .renew-instead-icon-id = 5433858061573858779
    .buy-another = Купить ещё одну
    .buy-another-icon = 💰
    .buy-another-icon-id = 5433718990532814817

saved-method =
    .unlink-card = карту •• { $last4 }
    .unlink-method = способ оплаты «{ $name }»
    .card = Сохранённая карта •• { $last4 }
    .unnumbered = { $name } (сохранено)
btn-saved-method =
    .item = { $card }
    .remove = Отвязать
    .remove-icon = 🗑
ntf-saved-method =
    .removed = ✅ Карта отвязана.
    .gone = ⚠️ Эта карта уже отвязана.
    .charging = ⏳ Оплата этой картой ещё обрабатывается. Отвязать карту можно после её результата.
msg-saved-methods =
    <b>💳 Сохранённые способы оплаты</b>

    { $count ->
        [0] Сохранённых карт нет.
       *[other] Этими картами оплачиваются покупки и автопродление. Выберите карту, чтобы отвязать её.
    }
msg-saved-method-remove =
    <b>Отвязать { $card }?</b>

    Автопродление выключится у подписок: { $subscriptions }. Сами подписки останутся до конца срока.

msg-payment-result-success =
    <b>[✅](emoji:5433838236004820271) Оплата прошла успешно!</b>

    { $purchase_type ->
    [RENEW] Подписка { $plan_name } продлена.
    [CHANGE] Тариф изменён на { $plan_name }.
    *[NEW] Подписка { $plan_name } активирована. Чтобы начать пользоваться сервисом, нажмите «Подключиться» и следуйте инструкциям!
    }
msg-payment-result-failed =
    <b>[❌](emoji:5433773811495378237) Произошла ошибка!</b>

    Не волнуйтесь, техподдержка уже уведомлена и свяжется с вами в ближайшее время. Приносим извинения за неудобства.
msg-payment-result-canceled = <b>Оплата отменена.</b> Заказ больше не действует — можно оформить его заново.

btn-payment-result =
    .subscription = Моя подписка
    .subscription-icon = 💎
    .subscription-icon-id = 5431887891355703774
    .retry = Попробовать снова
    .retry-icon = 🔄
    .retry-icon-id = 5431450139698962745
    .menu = Главное меню
    .menu-icon = 🏠
    .menu-icon-id = 5433682723828966023

gateway-method-name =
    .SBP = СБП
    .BANK_CARD = Карта
    .SBERPAY = SberPay
    .TPAY = T-Pay
    .ALFA_PAY = Alfa Pay
    .YOO_MONEY = ЮMoney
    .ALL = Все способы

gateway-name =
    .TELEGRAM_STARS = Telegram Stars
    .YOOKASSA = ЮKassa
    .YOOMONEY = ЮMoney
    .VALUTIX = Valutix
    .CRYPTOMUS = Cryptomus
    .HELEKET = Heleket
    .CRYPTOPAY = CryptoPay
    .FREEKASSA = FreeKassa
    .MULENPAY = MulenPay
    .PAYMASTER = PayMaster
    .PLATEGA = Platega
    .ROBOKASSA = RoboKassa
    .URLPAY = UrlPay
    .WATA = WATA
    .ROLLYPAY = RollyPay
    .ANTILOPAY = Antilopay
    .PAYPALYCH = Paypalych
    .RIOPAY = RioPay
    .AURAPAY = AuraPay
    .SEVERPAY = SeverPay
    .LAVA = Lava
    .CLOUDPAYMENTS = CloudPayments
    .PAYPEAR = PayPear
    .CISPAY = cisPay
    .PAY_2328 = 2328.io
    .RECRYPTO = ReCrypto

ntf-referrals =
    .disabled = ❌ Реферальная программа сейчас не работает.
    .no-subscription = ❌ У вас нет подписки, к которой можно добавить бонусные дни.
    .days-redeemed = ✅ Бонусные дни успешно добавлены к вашей подписке.
    .redeem-failed = ❌ Бонусные дни нельзя добавить к этой подписке.
    .invalid-days = ❌ Отправьте целое число дней от 1 до { $max_days }.
    .code-reset = ✅ Ваша реферальная ссылка обновлена. Старая больше не будет работать.
    .reset-cooldown = ⏳ Обновить реферальную ссылку можно будет через { $wait }.
    .link-added = ✅ Ваша реферальная ссылка обновлена.
    .link-limit = ❌ Больше активных ссылок создать нельзя. Создать новую можно будет, когда одну из текущих используют или она истечёт.
    .link-invalid = ⚠️ Ссылка-приглашение недействительна: её уже использовали или срок действия истёк.

ntf-promocode =
    .not-found = ❌ Промокод не найден или недействителен.
    .expired = ❌ Срок действия промокода истек.
    .already-activated = ❌ Вы уже активировали данный промокод.
    .discount-not-better = ⚠️ Промокод не применён: ваша текущая скидка такая же или больше.
    .not-available = ❌ Промокод недоступен.
    .no-target-subscription = ❌ У вас нет активной подписки, к которой можно применить этот промокод.
    .link-no-target = 🎁 Промокод { $code } добавляет дни, трафик или устройства к подписке, но подходящей подписки у вас пока нет. Введите его позже в разделе «Промокод».
    .activated = ✅ Промокод успешно активирован!
    .activation-failed = ❌ Не удалось активировать промокод. Попробуйте позже.
    .too-many-attempts = ⏳ Слишком много попыток. Попробуйте через минуту.

msg-promocode-input =
    <b>[🎟](emoji:5431503878329774916) Промокод</b>

    Введите промокод.
msg-promocode-target =
    <b>🎟 Промокод</b>

    Выберите подписку, к которой применить промокод.
msg-promocode-confirm =
    <b>[🎟](emoji:5431503878329774916) Промокод <code>{ $promo_code }</code></b>

    {"["}🎁](emoji:5431744001361352063) Вы получите: { $promo_reward_type ->
        [DURATION] <b>+{ $promo_reward } { $promo_reward ->
            [one] день
            [few] дня
           *[other] дней
        }</b> к сроку подписки.
        [TRAFFIC] <b>+{ $promo_reward } ГБ</b> к лимиту трафика.
        [DEVICES] <b>+{ $promo_reward } { $promo_reward ->
            [one] устройство
            [few] устройства
           *[other] устройств
        }</b> к лимиту устройств.
        [SUBSCRIPTION] подписку <b>{ $promo_plan_name }</b> { $promo_reward ->
            [0] <b>навсегда</b>
           *[other] на <b>{ $promo_reward } { $promo_reward ->
                [one] день
                [few] дня
               *[other] дней
            }</b>
        }.
        [PERSONAL_DISCOUNT] постоянную <b>скидку { $promo_reward }%</b> на все покупки.
        [PURCHASE_DISCOUNT] <b>скидку { $promo_reward }%</b> на следующую покупку.
       *[other] награду на ваш аккаунт.
    }

    { $promo_reward_type ->
        [TRAFFIC] [⚠️](emoji:5431713747611722012) <i>Бонус сохранится при продлении, но сгорит при смене тарифа.</i>
        [DEVICES] [⚠️](emoji:5431713747611722012) <i>Бонус сохранится при продлении, но сгорит при смене тарифа.</i>
       *[other] { "" }
    }

    Нажмите «Подтвердить» для активации.
msg-promocode-confirm-will-replace = [⚠️](emoji:5431713747611722012) <i>У вас уже есть активная подписка. Она будет заменена новым планом, текущий остаток дней и трафик будут сброшены.</i>

btn-promocode =
    .confirm = Подтвердить
    .confirm-icon = ✅
    .confirm-icon-id = 5433838236004820271
    .cancel = Отмена
    .cancel-icon = ❌
    .cancel-icon-id = 5433773811495378237

platform-icon =
    .ios = 🍎
    .android = 🤖
    .windows = 🖥️
    .macos = 💻
    .linux = 🐧
    .default = 📱

btn-broadcast =
    .unsubscribe = Отписаться от рассылки
    .resubscribe = Снова получать акции
    .resubscribe-icon = 🔔

ntf-broadcast =
    .unsubscribed = Вы больше не будете получать акции. Сервисные сообщения продолжат приходить.
    .resubscribed = ✅ Вы снова будете получать акции.
    .promo-gone = ❌ Это предложение больше недоступно.
    .start-required = Нажмите /start, чтобы продолжить.

ntf-requirements =
    .channel = ❇️ Подпишитесь на наш канал и получайте бесплатные дни, акции и новости. После подписки нажмите «Подтвердить».
    .channel-not-found = ⚠️ Мы не видим вашу подписку на канал. Проверьте подписку и попробуйте снова.
    .trial-paused = ⚠️ Пробный период приостановлен — вы отписались от канала. Подпишитесь снова, чтобы возобновить доступ.
    .trial-resumed = ✅ Пробный период возобновлен.
    .trial-revoked = Вы отписались от канала, поэтому пробный период отозван. Повторная подписка на канал его не восстановит.

btn-requirements =
    .subscribe = Перейти в канал
    .subscribe-icon = ❤️
    .check = Подтвердить
    .check-icon = ✅
    .check-icon-id = 5433838236004820271

ntf-cabinet-login =
    .link = Нажмите кнопку, чтобы войти в веб-кабинет. Ссылка одноразовая и действует 5 минут.
    .expired = ⚠️ Ссылка для входа устарела. Запросите новую в кабинете.
    .unavailable = ⚠️ Вход в кабинет через Telegram сейчас недоступен. Попробуйте позже или войдите другим способом.
    .confirm-title = 🔐 Запрос на вход
    .confirm = Кто-то хочет войти в ваш личный кабинет через Telegram. Если это вы — нажмите «Войти».
    .device = Устройство
    .ip = IP-адрес
    .confirm-footer = Если вход запрашивали не вы, нажмите «Отмена».
    .confirmed-title = ✅ Вход подтверждён
    .confirmed = Вернитесь в браузер, чтобы продолжить.
    .declined = ❌ Вход отменён

btn-cabinet-login =
    .open = Войти в кабинет
    .open-icon = 🌐
    .confirm = Войти
    .confirm-icon = ✅
    .decline = Отмена
    .decline-icon = ❌

ntf-cabinet-link =
    .confirm-title = 🔗 Запрос на привязку
    .confirm = Кто-то хочет привязать этот Telegram к аккаунту в личном кабинете. Если это вы — нажмите «Привязать».
    .confirm-staff = Кто-то хочет привязать этот Telegram к аккаунту в панели управления. Если это вы — нажмите «Привязать».
    .staff-taken = ⚠️ Этот Telegram уже привязан к другому аккаунту магазина, поэтому к панели управления его привязать нельзя. Подробности — в панели управления.
    .confirm-merge = Кто-то хочет привязать этот Telegram к аккаунту в личном кабинете, ваш профиль в боте объединится с ним. Если это вы — нажмите «Привязать».
    .account = Аккаунт
    .confirm-footer = Если привязку запрашивали не вы, нажмите «Отмена».
    .confirmed-title = ✅ Привязка подтверждена
    .confirmed = Вернитесь в браузер — привязка завершится там.
    .declined = ❌ Привязка отменена
    .expired = ⚠️ Ссылка для привязки устарела. Запросите новую в кабинете.

btn-cabinet-link =
    .confirm = Привязать
    .confirm-icon = ✅
    .decline = Отмена
    .decline-icon = ❌

time-unit =
    .day = { $value ->
        [one] { $value } день
        [few] { $value } дня
       *[other] { $value } дней
    }
    .month = { $value ->
        [one] { $value } месяц
        [few] { $value } месяца
       *[other] { $value } месяцев
    }
    .year = { $value ->
        [one] { $value } год
        [few] { $value } года
       *[other] { $value } лет
    }
    .hour = { $value } ч
    .minute = { $value } мин
    .unlimited = Навсегда
    .no-expiry = бессрочно

inline-invite =
    .title = Пригласить друга
    .description = Отправить приглашение с бесплатным доступом
    .message =
        {"["}🌧](emoji:5433621018033823459) { $bot_name }

        Когда в интернете портится погода — у тебя всё равно ясно.

        Его не нужно выключать: банки, маркетплейсы и такси открываются как обычно — приложение само пропускает их мимо туннеля.

        {"["}🎁](emoji:5431744001361352063) Первые дни бесплатно.

btn-inline-invite =
    .start = [⚡](emoji:5431350621011746205) Подключиться
    .start-icon = ⚡

frg-purchase-recurring-required = Этот способ оплаты работает только с автопродлением: включите его, чтобы оплатить.

frg-subscription-recurring-retrying = <b>Автоплатёж не прошёл</b>
frg-subscription-recurring-keep =
    <b>Выключить автопродление?</b>
    Пока автопродление включено, подписка продлевается сама — не нужно следить за сроком, а перед списанием придёт уведомление с суммой.
    Без него доступ отключится { $expire_at }, если не продлить подписку вручную.
frg-subscription-recurring-pending = <b>Автоплатёж обрабатывается</b>. Ждём подтверждения от банка. Выключение автопродления не отменит этот платёж, только следующие.
frg-subscription-recurring-in-flight = <b>Автоплатёж обрабатывается</b>. Ждём подтверждения от банка. Выключение автопродления не отменит этот платёж, только следующие.
frg-subscription-recurring-reason = Причина: { $reason }.
frg-subscription-recurring-next-retry = Мы попробуем снова { $when }. Можно не ждать и продлить подписку вручную.
frg-subscription-recurring-next-payment = Следующее списание: { $when }.
frg-subscription-recurring-next-check = Следующая проверка платежа: { $when }.

msg-trial-captcha =
    Подтвердите, что вы не робот. Нажмите на эмодзи с картинки — он самый большой.
    Осталось попыток: { $attempts }.
msg-trial-captcha-cooldown = Слишком много неверных ответов. Попробуйте получить пробный период через час.
msg-trial-captcha-unavailable = Проверка временно недоступна. Попробуйте позже.
ntf-trial-captcha =
    .wrong = Неверно. Вот новая картинка.
    .stale = Эта картинка устарела. Выберите эмодзи на новой.
    .cooldown = Неверно. Попробуйте через час.
    .passed = Проверка пройдена. Подтвердите заказ ещё раз.
    .unavailable = Проверка временно недоступна. Попробуйте позже.
