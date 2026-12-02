# SPDX-License-Identifier: MIT
# Copyright (c) 2019-2026 Andrii Andrushchyshyn

import BigWorld
import cPickle
import functools
import zlib
import AccountCommands
from account_helpers import BattleResultsCache
from debug_utils import LOG_CURRENT_EXCEPTION

class FixedBattleResultsCache(object):

    fix_version = 1.9

    def __init__(self):
        self.__account = None
        self.__ignore = True
        self.__waiting = False
        self.__session = 0
        BattleResultsCache.clean()
        self.__cached = set()
        self.__callbacks = set()

    def onAccountBecomePlayer(self):
        self.__ignore = False
        self.__waiting = False

    def onAccountBecomeNonPlayer(self):
        self.__ignore = True
        self.__waiting = False
        self.__session += 1
        self.__callbacks.clear()

    def setAccount(self, account):
        self.__account = account

    def get(self, arenaUniqueID, callback):
        if self.__account is None:
            if callback is not None:
                callback(AccountCommands.RES_NON_PLAYER, None)
            return
        if not hasattr(self.__account, 'name'):
            if callback is not None:
                callback(AccountCommands.RES_NON_PLAYER, None)
            return
        errorCode, results = self.__checkErrorsAndGetFromCache(arenaUniqueID,
                                    self.__account.name)
        if errorCode in (AccountCommands.RES_CACHE, AccountCommands.RES_NON_PLAYER):
            self.__callbacks.discard((arenaUniqueID, callback))
            if callback is not None:
                callback(errorCode, results)
            return
        self.__callbacks.add((arenaUniqueID, callback, ))
        if errorCode != AccountCommands.RES_COOLDOWN:
            self.__waiting = True
            proxy = functools.partial(self.__onGetResponse, self.__session, arenaUniqueID)
            try:
                self.__account._doCmdInt3(AccountCommands.CMD_REQ_BATTLE_RESULTS,
                    arenaUniqueID, 0, 0, proxy)
            except TypeError:
                # Entity.base can vanish before onAccountBecomeNonPlayer — 2026-11-28
                self.__waiting = False
                self.__callbacks.discard((arenaUniqueID, callback, ))
                if callback is not None:
                    callback(AccountCommands.RES_FAILURE, None)
            return

    def getOther(self, arenaUniqueID, resultsSubUrl, callback):
        (errorCode, results) = self.__checkErrorsAndGetFromCache(arenaUniqueID,
                                    resultsSubUrl)
        if errorCode is not None:
            if callback is not None:
                callback(errorCode, results)
            return
        else:
            raise NotImplementedError

    def __checkErrorsAndGetFromCache(self, arenaUniqueID, uniqueFolderName):
        if self.__ignore:
            return (AccountCommands.RES_NON_PLAYER, None)
        elif arenaUniqueID in self.__cached:
            return self.__getFromCache(arenaUniqueID, uniqueFolderName)
        elif self.__waiting:
            return (AccountCommands.RES_COOLDOWN, None)
        else:
            return self.__getFromCache(arenaUniqueID, uniqueFolderName)

    def __getFromCache(self, arenaUniqueID, uniqueFolderName):
        battleResults = BattleResultsCache.load(uniqueFolderName, arenaUniqueID)
        if battleResults is None:
            return (None, None)
        self.__cached.add(arenaUniqueID)
        converted = BattleResultsCache.convertToFullForm(battleResults)
        return (AccountCommands.RES_CACHE, converted)

    def __onGetResponse(self, session, arenaUniqueID, requestID, resultID, errorStr, ext=None):
        if session != self.__session or self.__ignore:
            return
        if resultID == AccountCommands.RES_STREAM:
            proxy = functools.partial(self.__onStreamComplete, session, arenaUniqueID)
            self.__account._subscribeForStream(requestID, proxy)
        else:
            self.__finalizeResponse(arenaUniqueID, (resultID, None))

    def __onStreamComplete(self, session, arenaUniqueID, isSuccess, data):
        if session != self.__session or self.__ignore:
            return
        try:
            if isSuccess:
                battleResults = cPickle.loads(zlib.decompress(data))
                BattleResultsCache.save(self.__account.name, battleResults)
                converted = BattleResultsCache.convertToFullForm(battleResults)
                response = (AccountCommands.RES_STREAM, converted)
                self.__account.base.doCmdInt3(AccountCommands.REQUEST_ID_NO_RESPONSE,
                        AccountCommands.CMD_BATTLE_RESULTS_RECEIVED,
                        arenaUniqueID, 0, 0)
                self.__cached.add(arenaUniqueID)
            else:
                response = (AccountCommands.RES_FAILURE, None)
        except Exception:
            LOG_CURRENT_EXCEPTION()
            response = (AccountCommands.RES_FAILURE, None)
        self.__finalizeResponse(arenaUniqueID, response)

    def __resumeRequest(self, session, arenaUniqueID, callback):
        if session == self.__session and not self.__ignore:
            self.get(arenaUniqueID, callback)

    def __finalizeResponse(self, arenaUniqueID, data):
        session = self.__session
        self.__waiting = False
        for (_arenaUniqueID, callback, ) in self.__callbacks.copy():
            self.__callbacks.discard((_arenaUniqueID, callback, ))
            if _arenaUniqueID == arenaUniqueID:
                if callback is not None:
                    try:
                        callback(*data)
                    except Exception:
                        LOG_CURRENT_EXCEPTION()
            else:
                proxy = functools.partial(self.__resumeRequest, session, _arenaUniqueID, callback)
                BigWorld.callback(.0, proxy)

BattleResultsCache.BattleResultsCache = FixedBattleResultsCache
